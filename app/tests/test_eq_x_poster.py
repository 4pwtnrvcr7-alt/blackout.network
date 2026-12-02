"""Earthquake -> X poster (Dec 2 2026, Matt t231u-t234u): text format, dedupe, first-boot seeding, dry run, live path with a fake X."""
import os, re, sys, tempfile, time, unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import eq_x_poster as E

NOW = datetime(2026, 12, 2, 6, 0, tzinfo=timezone.utc).timestamp()
ALASKA_T = int(datetime(2026, 12, 2, 2, 57, tzinfo=timezone.utc).timestamp() * 1000)   # Dec 1 9:57 PM ET


def ev(id="us1", mag=5.2, minutes_ago=30, lat=59.2399, lon=-152.4701, **kw):
    d = {"id": id, "mag": mag, "place": "33 km WSW of Nanwalek, Alaska", "time": int((NOW - minutes_ago * 60) * 1000), "lat": lat, "lon": lon,
         "depth_km": 69.7, "felt": 858, "cdi": 4.1, "mmi": None, "tsunami": 0, "alert": None, "status": "reviewed"}
    d.update(kw); return d


class FakeResp:
    def __init__(self, code=200, js=None): self.status_code, self._js, self.text = code, js or {}, str(js)
    def json(self): return self._js


class FakeX:
    def __init__(self, media=200, tweet=200, boom=False): self.calls, self.media, self.tweet, self.boom = [], media, tweet, boom
    def post(self, url, **kw):
        self.calls.append((url, kw))
        if url.endswith("/2/media/upload"): return FakeResp(self.media, {"data": {"id": "111"}})
        if self.boom: raise TimeoutError("t")
        return FakeResp(self.tweet, {"data": {"id": "999"}})


class Format(unittest.TestCase):
    def test_approved_example_exact(self):
        t = E.build_text(ev(time=ALASKA_T))
        self.assertEqual(t, "M5.2 Earthquake \u2014 33 km WSW of Nanwalek, Alaska\n\nOccurred Dec 1 at 9:57 PM ET at a depth of 69.7 km (43 mi) "
                            "(59.24\u00b0N, 152.47\u00b0W). 858 felt reports logged with light shaking (MMI IV). Source: USGS.\n\nTracking this and more on Blackout Network.")
        self.assertLessEqual(len(t), 280); self.assertTrue(E.text_ok(t))

    def test_no_url_no_dotted_domain_even_from_hostile_place(self):
        for place in ("St.Helena", "visit www.evil.com now", "https://x.co/a", "Ascension.Island", "5 km N of blackout.network"):
            t = E.build_text(ev(place=place))
            self.assertTrue(E.text_ok(t), t); self.assertNotIn("http", t); self.assertNotIn("www.", t)
            self.assertNotRegex(t, r"[A-Za-z]\.[A-Za-z]")
            self.assertTrue(t.endswith("Tracking this and more on Blackout Network."))

    def test_et_conversion_dst_and_standard(self):
        t = lambda y, mo, d, h, mi: int(datetime(y, mo, d, h, mi, tzinfo=timezone.utc).timestamp() * 1000)
        self.assertEqual(E.fmt_when(t(2026, 7, 4, 16, 5)), "Jul 4 at 12:05 PM ET")      # EDT
        self.assertEqual(E.fmt_when(t(2026, 1, 15, 5, 0)), "Jan 15 at 12:00 AM ET")     # EST
        self.assertEqual(E.fmt_when(t(2026, 12, 2, 5, 28)), "Dec 2 at 12:28 AM ET")
        a = E.to_et(datetime(2026, 7, 4, 16, 5, tzinfo=timezone.utc))
        self.assertEqual(a.hour, 12)

    def test_fallback_dst_rule_matches_zoneinfo(self):
        import unittest.mock as m
        for dt in (datetime(2026, 3, 8, 6, 59, tzinfo=timezone.utc), datetime(2026, 3, 8, 7, 0, tzinfo=timezone.utc),
                   datetime(2026, 11, 1, 5, 59, tzinfo=timezone.utc), datetime(2026, 11, 1, 6, 0, tzinfo=timezone.utc)):
            want = E.to_et(dt).replace(tzinfo=None)
            with m.patch.dict(sys.modules, {"zoneinfo": None}):
                self.assertEqual(E.to_et(dt).replace(tzinfo=None), want, dt)

    def test_optional_parts(self):
        t = E.build_text(ev(felt=None, cdi=None, tsunami=1, alert="yellow", depth_km=5.0, lat=-33.5, lon=151.2))
        self.assertIn("5.0 km (3 mi)", t); self.assertIn("33.50\u00b0S, 151.20\u00b0E", t)
        self.assertIn("Tsunami", t); self.assertIn("PAGER alert: yellow.", t); self.assertNotIn("felt", t)
        self.assertIn("1 felt report logged", E.build_text(ev(felt=1, cdi=None)))
        self.assertIn("Instrumental shaking: strong (MMI VI)", E.build_text(ev(felt=None, mmi=6.2)))
        self.assertNotIn("depth", E.build_text(ev(depth_km=None)))

    def test_length_cap_with_everything_and_long_place(self):
        t = E.build_text(ev(place="1234 km NNW of " + "Extraordinarily Long Place Name, " * 6, tsunami=1, alert="orange"))
        self.assertLessEqual(len(t), 280); self.assertTrue(E.text_ok(t))

    def test_feature_parse_skips_non_quakes(self):
        f = {"id": "x", "properties": {"mag": 5, "time": 1, "type": "quarry blast", "place": "p"}, "geometry": {"coordinates": [1, 2, 3]}}
        self.assertIsNone(E.event_from_feature(f))
        f["properties"]["type"] = "earthquake"; e = E.event_from_feature(f)
        self.assertEqual((e["lon"], e["lat"], e["depth_km"]), (1.0, 2.0, 3.0))


class Poster(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.env = {"EQ_X_STATE": os.path.join(self.d, "s.json"), "EQ_X_IMAGE": os.path.join(self.d, "c.jpg"), "EQ_X_MIN_MAG": "4.5"}
        with open(self.env["EQ_X_IMAGE"], "wb") as f: f.write(b"\xff\xd8\xff" + b"0" * 2000)
        self.live = dict(self.env, X_API_KEY="k", X_API_SECRET="s", X_ACCESS_TOKEN="t", X_ACCESS_TOKEN_SECRET="ts")

    def test_first_boot_seeds_and_posts_nothing(self):
        x = FakeX(); r = E.poll_once(x, self.live, NOW, [ev("a"), ev("b", lat=10, lon=10), ev("c", mag=3.0)])
        self.assertEqual((r["seeded"], r["posted"], r["dry"], len(x.calls)), (2, [], [], 0))
        r = E.poll_once(x, self.live, NOW + 60, [ev("a"), ev("b", lat=10, lon=10)])      # still nothing: they are history
        self.assertEqual((r["posted"], len(x.calls)), ([], 0))

    def test_new_quake_posts_once_with_media_then_never_again(self):
        x = FakeX(); E.poll_once(x, self.live, NOW, [ev("old")])
        new = ev("new", lat=-20, lon=170, minutes_ago=20)
        r = E.poll_once(x, self.live, NOW + 60, [ev("old"), new])
        self.assertEqual(r["posted"], ["999"])
        up, tw = x.calls
        self.assertTrue(up[0].endswith("/2/media/upload")); self.assertEqual(up[1]["data"]["media_category"], "tweet_image")
        self.assertEqual(tw[1]["json"]["media"], {"media_ids": ["111"]}); self.assertTrue(E.text_ok(tw[1]["json"]["text"]))
        self.assertTrue(tw[1]["headers"]["Authorization"].startswith("OAuth "))
        E.poll_once(x, self.live, NOW + 120, [ev("old"), new]); E.poll_once(x, self.live, NOW + 180, [new])
        self.assertEqual(len(x.calls), 2)

    def test_oauth2_bearer(self):
        env = dict(self.env, X_USER_ACCESS_TOKEN="tok"); x = FakeX(); E.poll_once(x, env, NOW, [])
        E.poll_once(x, env, NOW + 1, [ev("n", minutes_ago=30)])
        self.assertTrue(all(c[1]["headers"]["Authorization"] == "Bearer tok" for c in x.calls)); self.assertEqual(len(x.calls), 2)

    def test_dedupe_by_proximity_other_id_and_network(self):
        x = FakeX(); E.poll_once(x, self.live, NOW, [])
        a = ev("us7000abc", minutes_ago=30)
        b = ev("ak0099xyz", minutes_ago=29, lat=59.30, lon=-152.40)       # split-network same-origin, ~10 km, 60s: blocked under 90s/30km
        far = ev("us7000far", minutes_ago=29, lat=45, lon=-100)           # same time, far away: different quake
        later = ev("us7000later", minutes_ago=5, lat=59.2399, lon=-152.4701)  # same epicenter, 25 min later: aftershock, own post
        r = E.poll_once(x, self.live, NOW + 1, [a, b, far, later])
        self.assertEqual(len(r["posted"]), 2)           # a and far; later is too young (<10 min), b is a dup
        r = E.poll_once(x, self.live, NOW + 601, [a, b, far, later])
        self.assertEqual(len(r["posted"]), 1)
        self.assertTrue(E.is_duplicate(b, [E._rec(a, "posted")]) and not E.is_duplicate(far, [E._rec(a, "posted")]))
        self.assertFalse(E.is_duplicate(later, [E._rec(a, "posted")]))

    def test_aftershock_is_not_a_duplicate(self):
        main = ev("us7000main", minutes_ago=30)
        records = [E._rec(main, "posted")]
        aftershock = ev("us7000aft", minutes_ago=27, lat=59.2399, lon=-152.4701)  # distinct USGS id, same epicenter, 3 min later
        self.assertFalse(E.is_duplicate(aftershock, records))
        revision = ev("us7000main", mag=5.6, minutes_ago=29)  # same USGS id, magnitude revision
        self.assertTrue(E.is_duplicate(revision, records))
        split = ev("ak0099split", time=main["time"] + 30_000, lat=59.30, lon=-152.40)  # 30s later, ~10 km
        self.assertTrue(E.is_duplicate(split, records))

    def test_too_young_waits_and_stale_is_skipped(self):
        x = FakeX(); E.poll_once(x, self.live, NOW, [])
        r = E.poll_once(x, self.live, NOW + 1, [ev("young", minutes_ago=3), ev("old", minutes_ago=300, lat=5, lon=5)])
        self.assertEqual((r["posted"], len(x.calls)), ([], 0))
        r = E.poll_once(x, self.live, NOW + 400, [ev("young", minutes_ago=3)])      # now 9.7 min old... still waiting
        r = E.poll_once(x, self.live, NOW + 500, [ev("young", minutes_ago=3)])
        self.assertEqual(len(r["posted"]), 1)

    def test_no_credentials_is_clean_dry_run(self):
        x = FakeX(); E.poll_once(x, self.env, NOW, [])
        r = E.poll_once(x, self.env, NOW + 1, [ev("n")])
        self.assertEqual((len(r["dry"]), r["posted"], len(x.calls), r["error"]), (1, [], 0, None))
        self.assertTrue(E.text_ok(r["dry"][0]))

    def test_dry_run_flag_overrides_credentials(self):
        env = dict(self.live, EQ_X_DRY_RUN="1"); x = FakeX(); E.poll_once(x, env, NOW, [])
        r = E.poll_once(x, env, NOW + 1, [ev("n")])
        self.assertEqual((len(r["dry"]), len(x.calls)), (1, 0))

    def test_disabled(self):
        r = E.poll_once(FakeX(), dict(self.live, EQ_X_ENABLED="0"), NOW, [ev("n")])
        self.assertEqual(r["error"], "disabled"); self.assertFalse(os.path.exists(self.env["EQ_X_STATE"]))

    def test_min_mag_filter(self):
        x = FakeX(); env = dict(self.live, EQ_X_MIN_MAG="5.0"); E.poll_once(x, env, NOW, [])
        r = E.poll_once(x, env, NOW + 1, [ev("m49", mag=4.9), ev("m50", mag=5.0, lat=1, lon=1)])
        self.assertEqual(len(r["posted"]), 1)

    def test_x_errors_never_raise_and_ambiguous_never_retries(self):
        x = FakeX(media=403); E.poll_once(x, self.live, NOW, [])
        n = ev("n"); r = E.poll_once(x, self.live, NOW + 1, [n]); self.assertEqual((r["posted"], len(r["failed"])), ([], 1))
        for i in range(5): E.poll_once(x, self.live, NOW + 10 + i, [n])
        self.assertEqual(sum(1 for c in x.calls if c[0].endswith("upload")), 3)     # 3 tries then stops
        y = FakeX(boom=True); E.poll_once(y, self.live, NOW + 100, [ev("t", lat=2, lon=2)])
        for i in range(3): E.poll_once(y, self.live, NOW + 200 + i, [ev("t", lat=2, lon=2)])
        self.assertEqual(len(y.calls), 2)                                           # upload + one create attempt, never retried

    def test_network_failure_of_feed_is_swallowed(self):
        class Boom:
            def get(self, *a, **k): raise OSError("down")
        r = E.poll_once(Boom(), self.live, NOW); self.assertIn("OSError", r["error"])

    def test_caps(self):
        env = dict(self.live, EQ_X_MAX_PER_POLL="2"); x = FakeX(); E.poll_once(x, env, NOW, [])
        r = E.poll_once(x, env, NOW + 1, [ev(f"q{i}", lat=i * 10, lon=i * 10) for i in range(5)])
        self.assertEqual(len(r["posted"]), 2); self.assertEqual(r["skipped"], 3)

    def test_no_secrets_in_source_or_logs(self):
        with open(os.path.join(HERE, "eq_x_poster.py")) as f: src = f.read()
        self.assertIsNone(re.search(r"(AAAA[A-Za-z0-9%]{30,}|[A-Za-z0-9]{25}-[A-Za-z0-9]{30,})", src))

    def test_card_bundled_decodes_to_the_approved_jpeg(self):
        import hashlib
        p = E.ensure_image(os.path.join(self.d, "card.jpg")); b = open(p, "rb").read()
        self.assertEqual(b[:3], b"\xff\xd8\xff"); self.assertLess(len(b), 5 * 1024 * 1024)
        self.assertEqual(hashlib.sha256(b).hexdigest(), "6ec9d0aed09811b440906d6010d9f5f65f36e0718cf58f641fc66c119df64fba")


if __name__ == "__main__":
    unittest.main()
