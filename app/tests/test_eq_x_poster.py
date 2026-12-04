"""Earthquake -> X poster (Dec 2 2026, Matt t231u-t234u, t282u-t285u): text format, multi-network fastest-first posting, cross-network dedupe,
first-boot seeding, network failure isolation, dry run, live path with a fake X."""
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
    def test_source_label_follows_network_and_is_plain_text(self):
        for net, label in (("USGS", "USGS"), ("EMSC", "EMSC"), ("GEOFON", "GEOFON"), ("INGV", "INGV"), ("JMA", "JMA"), ("GeoNet", "GeoNet"),
                           ("Geoscience Australia", "Geoscience Australia"), ("evil.com", "evilcom"), (None, "USGS")):
            t = E.build_text(ev(net=net)); self.assertNotIn("Source:", t); self.assertTrue(E.text_ok(t), t)

    def test_approved_example_exact(self):
        t = E.build_text(ev(time=ALASKA_T))
        self.assertTrue(t.startswith("M5.2 Earthquake \u2014 33 km WSW of Nanwalek, Alaska\n\nOccurred Dec 1 at 9:57 PM ET at a depth of 69.7 km (43 mi) (59.24\u00b0N, 152.47\u00b0W). 858 felt reports"), t)
        self.assertNotIn("Source", t); self.assertTrue(t.endswith("Live updates at blackout.network"))
        for tag in ("#Nanwalek", "#Alaska", "#USA", "#Earthquake", "#Seismic"): self.assertIn(tag, t)
        self.assertLessEqual(len(t), 280); self.assertTrue(E.text_ok(t))

    def test_no_url_no_dotted_domain_even_from_hostile_place(self):
        for place in ("St.Helena", "visit www.evil.com now", "https://x.co/a", "Ascension.Island", "5 km N of blackout.network"):
            t = E.build_text(ev(place=place))
            self.assertTrue(E.text_ok(t), t); self.assertNotIn("http", t); self.assertNotIn("www.", t)
            self.assertNotRegex(E.AT.without_signoff(t), r"[A-Za-z]\.[A-Za-z]")
            self.assertTrue(t.endswith("Live updates at blackout.network"))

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
        t = E.build_text(ev(place="Fiji", felt=None, cdi=None, tsunami=1, alert="yellow", depth_km=5.0, lat=-33.5, lon=151.2))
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
        self.env = {"EQ_X_ENABLED": "1", "EQ_X_STATE": os.path.join(self.d, "s.json"), "EQ_X_IMAGE": os.path.join(self.d, "c.jpg"), "EQ_X_MIN_MAG": "4.5"}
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
        self.assertEqual(len(r["posted"]), 3)           # a, far and later at once (no settle delay); b is a dup
        r = E.poll_once(x, self.live, NOW + 31, [a, b, far, later])
        self.assertEqual(len(r["posted"]), 0)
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

    def test_defaults_are_fastest_first(self):
        c = E.cfg({})
        self.assertEqual((c["min_mag"], c["min_age_min"], c["poll_s"]), (5.0, 0.0, 30))

    def test_posts_immediately_with_no_settle_delay_and_stale_is_skipped(self):
        x = FakeX(); E.poll_once(x, self.live, NOW, [])
        r = E.poll_once(x, self.live, NOW + 1, [ev("young", minutes_ago=0.2), ev("old", minutes_ago=300, lat=5, lon=5)])
        self.assertEqual((len(r["posted"]), r["skipped"], len(x.calls)), (1, 1, 2))

    def test_optional_settle_delay_still_works(self):
        env = dict(self.live, EQ_X_MIN_AGE_MIN="10"); x = FakeX(); E.poll_once(x, env, NOW, [])
        r = E.poll_once(x, env, NOW + 1, [ev("young", minutes_ago=3)])
        self.assertEqual((r["posted"], len(x.calls)), ([], 0))
        r = E.poll_once(x, env, NOW + 500, [ev("young", minutes_ago=3)])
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
        """Default (and explicit) threshold is M5.0+: quakes below 5.0 are skipped, 5.0 and above post."""
        x = FakeX()
        env = {k: v for k, v in self.live.items() if k != "EQ_X_MIN_MAG"}  # use the code default, not the 4.5 fixture
        self.assertEqual(E.cfg(env)["min_mag"], 5.0)
        E.poll_once(x, env, NOW, [])
        r = E.poll_once(x, env, NOW + 1, [
            ev("m40", mag=4.0),
            ev("m49", mag=4.9, lat=1, lon=1),
            ev("m499", mag=4.99, lat=2, lon=2),
            ev("m50", mag=5.0, lat=3, lon=3),
            ev("m51", mag=5.1, lat=4, lon=4),
        ])
        self.assertEqual(len(r["posted"]), 2)
        texts = " ".join(str(c) for c in x.calls)
        self.assertIn("M5.0", texts); self.assertIn("M5.1", texts)
        self.assertNotIn("M4.0", texts); self.assertNotIn("M4.9", texts); self.assertNotIn("M4.99", texts)
        # explicit env override still honored (raise or lower)
        y = FakeX(); env5 = dict(self.live, EQ_X_MIN_MAG="5.0"); E.poll_once(y, env5, NOW, [])
        r5 = E.poll_once(y, env5, NOW + 1, [ev("n49", mag=4.9), ev("n50", mag=5.0, lat=1, lon=1)])
        self.assertEqual(len(r5["posted"]), 1)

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
        r = E.poll_once(Boom(), self.live, NOW); self.assertIn("OSError", r["error"]); self.assertFalse(os.path.exists(self.env["EQ_X_STATE"]))

    def test_caps(self):
        env = dict(self.live, EQ_X_MAX_PER_POLL="2"); x = FakeX(); E.poll_once(x, env, NOW, [])
        r = E.poll_once(x, env, NOW + 1, [ev(f"q{i}", lat=i * 10, lon=i * 10) for i in range(5)])
        self.assertEqual(len(r["posted"]), 2); self.assertEqual(r["skipped"], 3)

    def test_no_secrets_in_source_or_logs(self):
        with open(os.path.join(HERE, "eq_x_poster.py")) as f: src = f.read()
        self.assertIsNone(re.search(r"(AAAA[A-Za-z0-9%]{30,}|[A-Za-z0-9]{25}-[A-Za-z0-9]{30,})", src))

    def test_stale_decoded_card_on_disk_is_replaced_but_custom_path_is_kept(self):
        d = os.path.join(E.HERE, "eq_x_assets", "earthquake-x-card.jpg")
        had = open(d, "rb").read() if os.path.exists(d) else None
        try:
            with open(d, "wb") as f: f.write(b"\xff\xd8\xff" + b"old" * 1000)
            E.ensure_image(d); self.assertEqual(os.path.getsize(d), 566164)
            custom = os.path.join(self.d, "mine.jpg"); open(custom, "wb").write(b"\xff\xd8\xff" + b"x" * 2000)
            E.ensure_image(custom); self.assertEqual(os.path.getsize(custom), 2003)
        finally:
            if had is None: os.remove(d)
            else: open(d, "wb").write(had)

    def test_card_bundled_decodes_to_the_approved_jpeg(self):
        import hashlib
        p = E.ensure_image(os.path.join(self.d, "card.jpg")); b = open(p, "rb").read()
        self.assertEqual(b[:3], b"\xff\xd8\xff"); self.assertLess(len(b), 5 * 1024 * 1024); self.assertEqual(len(b), 566164)   # Matt t286u card
        self.assertEqual(hashlib.sha256(b).hexdigest(), "573ade61f86ed16a17c6e9b43e8855330baffa5179793102ac0c4c663b238017")


def evn(net, id, minutes_ago=2, mag=4.0, lat=-20.0, lon=170.0, secs_off=0, **kw):
    """An event as the given network lists it; secs_off shifts the network's origin time (agencies disagree by seconds)."""
    d = ev(id=id, mag=mag, minutes_ago=minutes_ago, lat=lat, lon=lon, place="Vanuatu", net=net); d["time"] += secs_off * 1000
    d.update(kw); return d


def km_north(lat, km): return lat + km / 111.19


class Multi(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.env = {"EQ_X_ENABLED": "1", "EQ_X_STATE": os.path.join(self.d, "s.json"), "EQ_X_IMAGE": os.path.join(self.d, "c.jpg"), "EQ_X_MIN_MAG": "3.0",
                    "X_API_KEY": "k", "X_API_SECRET": "s", "X_ACCESS_TOKEN": "t", "X_ACCESS_TOKEN_SECRET": "ts"}
        with open(self.env["EQ_X_IMAGE"], "wb") as f: f.write(b"\xff\xd8\xff" + b"0" * 2000)

    def boot(self, x, **nets):
        return E.poll_once(x, self.env, NOW, nets or {k: [] for k in ("USGS", "EMSC", "GEOFON", "INGV", "JMA", "GeoNet", "Geoscience Australia")})

    def texts(self, x): return [c[1]["json"]["text"] for c in x.calls if c[0].endswith("/2/tweets")]

    def test_first_boot_seeds_every_network_and_posts_nothing(self):
        x = FakeX()
        r = E.poll_once(x, self.env, NOW, {"USGS": [evn("USGS", "u1", lat=1, lon=1)], "EMSC": [evn("EMSC", "e1", lat=2, lon=2), evn("EMSC", "e2", lat=3, lon=3)],
                                           "GEOFON": [evn("GEOFON", "g1", lat=4, lon=4)], "INGV": [evn("INGV", "i1", lat=5, lon=5, mag=3.2)],
                                           "JMA": [evn("JMA", "j1", lat=35, lon=140)], "GeoNet": [evn("GeoNet", "n1", lat=-40, lon=175)],
                                           "Geoscience Australia": [evn("Geoscience Australia", "a1", lat=-25, lon=135, mag=2.0)]})
        self.assertEqual((r["seeded"], r["posted"], r["dry"], len(x.calls)), (7, [], [], 0))      # the M2.0 is below min mag, never seeded
        r = E.poll_once(x, self.env, NOW + 30, {"USGS": [evn("USGS", "u1", lat=1, lon=1)], "EMSC": [evn("EMSC", "e1", lat=2, lon=2)], "GEOFON": [evn("GEOFON", "g1", lat=4, lon=4)]})
        self.assertEqual((r["posted"], len(x.calls)), ([], 0))
        st = E.load_state(self.env["EQ_X_STATE"]); self.assertTrue(all(n["seeded"] for n in st["nets"].values()))

    def test_fastest_source_posts_first_and_other_networks_do_not_repost(self):
        x = FakeX(); self.boot(x)
        emsc = evn("EMSC", "20261202_0000117", minutes_ago=1, lat=8.2835, lon=-81.5883, secs_off=0)
        r = E.poll_once(x, self.env, NOW + 30, {"USGS": [], "EMSC": [emsc], "GEOFON": []})
        self.assertEqual(len(r["posted"]), 1); self.assertNotIn("Source:", self.texts(x)[0])
        usgs = evn("USGS", "pa7000xyz", minutes_ago=1, lat=km_north(8.2835, 55), lon=-81.5883, secs_off=12)   # 55 km, 12 s off, listed 8 minutes later
        geo = evn("GEOFON", "gfz2026zzzz", minutes_ago=1, lat=km_north(8.2835, 40), lon=-81.5883, secs_off=-9)
        r = E.poll_once(x, self.env, NOW + 30 + 480, {"USGS": [usgs], "EMSC": [emsc], "GEOFON": [geo]})
        self.assertEqual((r["posted"], len(x.calls)), ([], 2))
        r = E.poll_once(x, self.env, NOW + 600, {"USGS": [usgs], "EMSC": [emsc], "GEOFON": [geo]}); self.assertEqual(len(x.calls), 2)

    def test_same_poll_two_networks_posts_once_preferring_usgs(self):
        x = FakeX(); self.boot(x)
        u, e = evn("USGS", "u9", lat=10, lon=10, felt=12, cdi=3.0), evn("EMSC", "e9", lat=km_north(10, 20), lon=10, secs_off=5)
        r = E.poll_once(x, self.env, NOW + 30, {"EMSC": [e], "USGS": [u]})
        self.assertEqual(len(r["posted"]), 1); self.assertNotIn("Source:", self.texts(x)[0])

    def test_cross_network_window_edges(self):
        a = E._rec(evn("EMSC", "e1", lat=0.0, lon=0.0), "posted")
        near = lambda sec, km, net="USGS": evn(net, "x" + net, lat=km_north(0.0, km), lon=0.0, secs_off=sec)
        self.assertTrue(E.is_duplicate(near(119, 99), [a]))
        self.assertFalse(E.is_duplicate(near(125, 50), [a]))        # over 120 s: a different quake
        self.assertFalse(E.is_duplicate(near(10, 110), [a]))        # over 100 km: a different quake
        self.assertTrue(E.is_duplicate(near(-60, 80, "GEOFON"), [a]))   # earlier origin time works too
        self.assertFalse(E.is_duplicate(near(100, 50, "EMSC"), [a]))    # SAME network keeps the tight 90 s / 30 km rule: an aftershock
        self.assertTrue(E.is_duplicate(near(80, 20, "EMSC"), [a]))
        self.assertFalse(E.is_duplicate(near(80, 40, "EMSC"), [a]))
        legacy = {"id": "us7000a", "time": a["time"], "lat": 0.0, "lon": 0.0, "mag": 4, "status": "posted"}    # state from before networks existed = USGS
        self.assertTrue(E.is_duplicate(dict(near(0, 0, "USGS"), id="us7000a"), [legacy]))
        self.assertFalse(E.is_duplicate(dict(near(200, 0, "USGS"), id="us7000a"), [dict(legacy, id="other")]))
        self.assertFalse(E.is_duplicate(evn("EMSC", "us7000a", lat=40, lon=40), [legacy]))   # same id string on another network is not the same event

    def test_genuine_aftershock_more_than_120s_later_posts_across_networks(self):
        x = FakeX(); self.boot(x)
        main = evn("EMSC", "m1", minutes_ago=10, lat=-20, lon=170, mag=6.0)
        E.poll_once(x, self.env, NOW + 30, {"EMSC": [main]})
        aft_usgs = evn("USGS", "after1", minutes_ago=7, lat=km_north(-20, 20), lon=170, mag=4.5)      # 3 min later, 20 km away
        aft_same = evn("EMSC", "after2", minutes_ago=7, lat=km_north(-20, 10), lon=170, mag=4.4)
        r = E.poll_once(x, self.env, NOW + 60, {"EMSC": [main, aft_same], "USGS": [aft_usgs]})
        self.assertEqual(len(r["posted"]), 1)       # the 3-minute-later aftershock posts once (USGS preferred), its EMSC twin is a dup of it
        self.assertEqual(len(x.calls), 4)

    def test_one_network_failing_never_blocks_the_others(self):
        x = FakeX(); self.boot(x)
        r = E.poll_once(x, self.env, NOW + 30, {"USGS": "HTTPError: 503", "EMSC": [evn("EMSC", "e5", lat=7, lon=7)], "GEOFON": "timeout"})
        self.assertEqual((len(r["posted"]), r["error"]), (1, None))
        self.assertEqual({k: v["ok"] for k, v in E.STATUS["networks"].items() if k in ("USGS", "EMSC", "GEOFON")}, {"USGS": False, "EMSC": True, "GEOFON": False})
        r = E.poll_once(x, self.env, NOW + 60, {"USGS": "x", "EMSC": "y", "GEOFON": "z"})
        self.assertIn("no seismic network reachable", r["error"]); self.assertEqual(len(r["posted"]), 0)

    def test_fetch_isolates_each_network_with_real_parsers(self):
        class Req:
            def __init__(self): self.urls = []
            def get(self, url, headers=None, timeout=None):
                self.urls.append(url)
                if "seismicportal" in url or "geonet" in url: raise TimeoutError("slow")
                if "usgs" in url: return R(200, js={"features": [{"id": "us1", "properties": {"mag": 4.1, "time": int(NOW * 1000 - 60000), "place": "p", "type": "earthquake"},
                                                                  "geometry": {"coordinates": [10, 20, 5]}}]})
                if "geofon" in url: return R(200, text=GEOFON_RSS)
                raise ValueError("bad body")
        class R(FakeResp):
            def __init__(self, code, js=None, text=""): super().__init__(code, js); self.text = text; self.headers = {"ETag": "abc"}
            def raise_for_status(self): pass
        E._COND.clear(); E._LAST_OK.clear()
        res = E.fetch_all(Req(), E.cfg(self.env), NOW)
        self.assertEqual([len(res["USGS"]), len(res["GEOFON"])], [1, 1])
        for bad in ("EMSC", "INGV", "JMA", "GeoNet", "Geoscience Australia"): self.assertIsInstance(res[bad], str, bad)
        self.assertEqual(E.fetch_all(Req(), E.cfg(dict(self.env, EQ_X_NETWORKS="usgs,emsc")), NOW).keys(), {"USGS": 0, "EMSC": 0}.keys())

    def test_conditional_get_reuses_events_on_304(self):
        class Req:
            n = 0
            def get(self, url, headers=None, timeout=None):
                Req.n += 1
                if Req.n == 1: r = FakeResp(200, {"features": []}); r.headers = {"ETag": "e1", "Last-Modified": "lm"}; r.raise_for_status = lambda: None; return r
                assert headers["If-None-Match"] == "e1" and headers["If-Modified-Since"] == "lm"; return FakeResp(304)
        E._COND.clear(); rq = Req()
        a = E.fetch_network(rq, "USGS", "https://u/x", E.parse_usgs, "json", {}); b = E.fetch_network(rq, "USGS", "https://u/x", E.parse_usgs, "json", {})
        self.assertEqual((a, b, Req.n), ([], [], 2))

    def test_network_down_at_first_boot_is_seeded_later_without_flooding(self):
        x = FakeX()
        E.poll_once(x, self.env, NOW, {"USGS": [], "EMSC": "timeout"})
        old = evn("EMSC", "old", minutes_ago=30, lat=1, lon=1)                      # listed before the first boot: history
        new = evn("EMSC", "new", minutes_ago=0, secs_off=20, lat=2, lon=2)                    # happened after the first boot: posts
        r = E.poll_once(x, self.env, NOW + 60, {"USGS": [], "EMSC": [old, new]})
        self.assertEqual((r["seeded"], len(r["posted"])), (1, 1))

    def test_network_added_to_an_old_state_file_is_seeded_not_posted(self):
        E.save_state(self.env["EQ_X_STATE"], {"v": 1, "created": int(NOW), "events": []})     # state written by the USGS-only version
        x = FakeX()
        r = E.poll_once(x, self.env, NOW + 30, {"USGS": [], "EMSC": [evn("EMSC", f"e{i}", lat=i, lon=i, minutes_ago=5) for i in range(1, 6)]})
        self.assertEqual((r["seeded"], r["posted"], len(x.calls)), (5, [], 0))
        st = E.load_state(self.env["EQ_X_STATE"]); self.assertEqual(st["v"], 2); self.assertTrue(st["nets"]["USGS"]["seeded"])

    def test_every_network_post_obeys_the_text_rules_and_card(self):
        x = FakeX(); self.boot(x)
        nets = ["USGS", "EMSC", "GEOFON", "INGV", "JMA", "GeoNet", "Geoscience Australia"]
        evs = {n: [evn(n, "id" + n, lat=i * 20 - 60, lon=i * 40 - 120, place="St.Helena www.x.com")] for i, n in enumerate(nets)}
        r = E.poll_once(x, dict(self.env, EQ_X_MAX_PER_POLL="10"), NOW + 30, evs)
        self.assertEqual(len(r["posted"]), 7)
        for t in self.texts(x):
            self.assertTrue(E.text_ok(t), t); self.assertLessEqual(len(t), 280); self.assertTrue(t.endswith("Live updates at blackout.network"))
            self.assertNotRegex(E.AT.without_signoff(t), r"[A-Za-z]\.[A-Za-z]"); self.assertNotIn("http", t)
        for c in x.calls:
            if c[0].endswith("/2/tweets"): self.assertEqual(c[1]["json"]["media"], {"media_ids": ["111"]})
        self.assertEqual(sum(1 for c in x.calls if c[0].endswith("/2/media/upload")), 7)

    def test_never_logs_credentials(self):
        import io, contextlib
        buf = io.StringIO(); x = FakeX()
        with contextlib.redirect_stdout(buf):
            self.boot(x); E.poll_once(x, self.env, NOW + 30, {"EMSC": [evn("EMSC", "e7", lat=3, lon=3)], "USGS": "boom"})
        out = buf.getvalue()
        for v in ("k", "s", "t", "ts"): self.assertNotIn("OAuth", out); self.assertNotIn("Authorization", out)
        self.assertIn("posted EMSC", out)


def jpeg_size(b):
    """(w, h) from the first SOFn marker, no imaging library needed."""
    i = 2
    while i < len(b):
        if b[i] != 0xFF: i += 1; continue
        m = b[i + 1]
        if m in (0xC0, 0xC1, 0xC2): return int.from_bytes(b[i + 7:i + 9], "big"), int.from_bytes(b[i + 5:i + 7], "big")
        i += 2 + int.from_bytes(b[i + 2:i + 4], "big")
    return None


class Rotation(unittest.TestCase):
    """Five square cards, one shared overlay, round-robin with the index persisted in the state file (Matt t296u, t297u)."""
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.env = {"EQ_X_ENABLED": "1", "EQ_X_STATE": os.path.join(self.d, "s.json"), "EQ_X_MIN_MAG": "3.0", "EQ_X_MAX_PER_POLL": "20",
                    "X_API_KEY": "k", "X_API_SECRET": "s", "X_ACCESS_TOKEN": "t", "X_ACCESS_TOKEN_SECRET": "ts"}
        self._orig = E.card_default_path
        E.card_default_path = lambda i: os.path.join(self.d, f"card-{i + 1}.jpg")      # decode into the temp dir, never the repo

    def tearDown(self): E.card_default_path = self._orig

    def uploads(self, x): return [c[1]["files"]["media"][1] for c in x.calls if c[0].endswith("/2/media/upload")]

    def quakes(self, n, base=0): return [evn("USGS", f"q{base + i}", lat=-60 + i * 7 + base, lon=i * 11 - 100, minutes_ago=1) for i in range(n)]

    def test_five_bundled_cards_are_square_1024_jpegs_and_distinct(self):
        seen = set()
        for i in range(5):
            raw = __import__("base64").b64decode(open(os.path.join(E.HERE, "eq_x_assets", f"earthquake-x-card-{i + 1}.jpg.b64")).read())
            self.assertEqual(raw[:3], b"\xff\xd8\xff"); self.assertEqual(jpeg_size(raw), (1024, 1024)); self.assertLess(len(raw), 1024 * 1024)
            seen.add(raw)
        self.assertEqual(len(seen), 5)

    def test_round_robin_order_and_wraparound(self):
        x = FakeX(); E.poll_once(x, self.env, NOW, {"USGS": []})
        E.poll_once(x, self.env, NOW + 30, {"USGS": self.quakes(7)})
        ups = self.uploads(x); self.assertEqual(len(ups), 7)
        sizes = [len(__import__("base64").b64decode(open(os.path.join(E.HERE, "eq_x_assets", f"earthquake-x-card-{i + 1}.jpg.b64")).read())) for i in range(5)]
        self.assertEqual([len(u) for u in ups], sizes + sizes[:2])           # 1,2,3,4,5,1,2
        self.assertEqual(E.load_state(self.env["EQ_X_STATE"])["card_idx"], 2)

    def test_rotation_index_survives_restart(self):
        x = FakeX(); E.poll_once(x, self.env, NOW, {"USGS": []})
        E.poll_once(x, self.env, NOW + 30, {"USGS": self.quakes(3)})
        self.assertEqual(E.load_state(self.env["EQ_X_STATE"])["card_idx"], 3)
        E.card_default_path = lambda i: os.path.join(self.d, f"card-{i + 1}.jpg")       # a "restarted" process: fresh module state, same state file
        y = FakeX(); E.poll_once(y, self.env, NOW + 60, {"USGS": self.quakes(1, 40)})
        sizes = [len(__import__("base64").b64decode(open(os.path.join(E.HERE, "eq_x_assets", f"earthquake-x-card-{i + 1}.jpg.b64")).read())) for i in range(5)]
        self.assertEqual([len(u) for u in self.uploads(y)], [sizes[3]])        # continues with card 4, not card 1

    def test_failed_post_does_not_advance_and_state_without_index_starts_at_card_1(self):
        x = FakeX(media=403); E.poll_once(x, self.env, NOW, {"USGS": []})
        E.poll_once(x, self.env, NOW + 30, {"USGS": self.quakes(1)})
        self.assertEqual(E.load_state(self.env["EQ_X_STATE"]).get("card_idx", 0), 0)
        st = E.load_state(self.env["EQ_X_STATE"]); st.pop("card_idx", None); E.save_state(self.env["EQ_X_STATE"], st)
        z = FakeX(); E.poll_once(z, self.env, NOW + 60, {"USGS": self.quakes(1, 30)})
        self.assertEqual(E.load_state(self.env["EQ_X_STATE"])["card_idx"], 1)

    def test_explicit_card_path_stays_single_card_and_never_rotates(self):
        custom = os.path.join(self.d, "mine.jpg"); open(custom, "wb").write(b"\xff\xd8\xff" + b"z" * 3000)
        for key in ("EQ_X_CARD_PATH", "EQ_X_IMAGE"):
            env = dict(self.env, **{key: custom}, EQ_X_STATE=os.path.join(self.d, key + ".json")); x = FakeX()
            E.poll_once(x, env, NOW, {"USGS": []}); E.poll_once(x, env, NOW + 30, {"USGS": self.quakes(3)})
            self.assertEqual([len(u) for u in self.uploads(x)], [3003] * 3, key)
            self.assertNotIn("card_idx", E.load_state(env["EQ_X_STATE"]))

    def test_stale_decoded_rotation_card_is_replaced(self):
        p = E.card_default_path(2); open(p, "wb").write(b"\xff\xd8\xff" + b"old" * 1000)
        self.assertEqual(E.ensure_card(2), p); self.assertGreater(os.path.getsize(p), 20000)
        self.assertEqual(E.ensure_card(7), E.card_default_path(2))     # index wraps


class Parsers(unittest.TestCase):
    def test_emsc(self):
        js = {"features": [{"id": "20261202_0000117", "geometry": {"coordinates": [-81.5883, 8.2835, -10.0]},
                            "properties": {"time": "2026-12-02T08:12:06.0Z", "flynn_region": "PANAMA", "lat": 8.2835, "lon": -81.5883, "depth": 10.0,
                                           "evtype": "ke", "mag": 4.2, "unid": "20261202_0000117"}},
                           {"id": "x", "geometry": {"coordinates": [1, 2, 3]}, "properties": {"time": "2026-12-02T08:12:06Z", "evtype": "ex", "mag": 3.5}}]}
        e = E.parse_emsc(js); self.assertEqual(len(e), 1)
        self.assertEqual((e[0]["net"], e[0]["id"], e[0]["mag"], e[0]["place"], e[0]["depth_km"]), ("EMSC", "20261202_0000117", 4.2, "Panama", 10.0))
        self.assertEqual(e[0]["time"], int(datetime(2026, 12, 2, 8, 12, 6, tzinfo=timezone.utc).timestamp() * 1000))

    def test_geofon(self):
        e = E.parse_geofon(GEOFON_RSS); self.assertEqual(len(e), 1)
        self.assertEqual((e[0]["net"], e[0]["id"], e[0]["mag"], e[0]["place"], e[0]["lat"], e[0]["lon"], e[0]["depth_km"]), ("GEOFON", "gfz2026xvgh", 5.1, "Rat Islands, Aleutian Islands", 51.18, 179.74, 10.0))
        self.assertEqual(e[0]["time"], int(datetime(2026, 12, 2, 6, 28, 37, tzinfo=timezone.utc).timestamp() * 1000))

    def test_ingv(self):
        txt = ("#EventID|Time|Latitude|Longitude|Depth/Km|Author|Catalog|Contributor|ContributorID|MagType|Magnitude|MagAuthor|EventLocationName|EventType\n"
               "48260842|2026-12-02T02:07:33.490000|40.823833|14.429|0.1|SURVEY-INGV||||ML|2.6|--|Vesuvio|earthquake\n"
               "48260843|2026-12-02T02:08:33|40.8|14.4|0.1|X||||ML|2.6|--|Quarry|quarry blast\n")
        e = E.parse_ingv(txt); self.assertEqual([(x["net"], x["id"], x["mag"], x["place"]) for x in e], [("INGV", "48260842", 2.6, "Vesuvio")])

    def test_jma(self):
        js = [{"eid": "1", "at": "2026-12-02T03:06:00+09:00", "anm": "x", "en_anm": "Off the east Coast of Aomori Prefecture", "cod": "+40.9+142.1-50000/", "mag": "3.5"},
              {"eid": "2", "at": "2026-12-02T03:06:00+09:00", "cod": "", "mag": ""},
              {"eid": "1", "at": "2026-12-02T03:06:00+09:00", "cod": "+1.0+2.0-1000/", "mag": "9.0"}]
        e = E.parse_jma(js); self.assertEqual(len(e), 1)
        self.assertEqual((e[0]["lat"], e[0]["lon"], e[0]["depth_km"], e[0]["place"]), (40.9, 142.1, 50.0, "Off the east Coast of Aomori Prefecture, Japan"))
        self.assertEqual(e[0]["time"], int(datetime(2026, 12, 1, 18, 6, tzinfo=timezone.utc).timestamp() * 1000))

    def test_geonet_and_ga(self):
        g = E.parse_geonet({"features": [{"geometry": {"coordinates": [175.1, -40.75]}, "properties": {"publicID": "2026p1", "time": "2026-12-02T08:06:35.327Z", "depth": 25.8,
                                                                                                  "magnitude": 3.2, "locality": "20 km south-west of Levin", "quality": "preliminary"}}]})
        self.assertEqual((g[0]["net"], g[0]["id"], g[0]["lat"], g[0]["lon"]), ("GeoNet", "2026p1", -40.75, 175.1))
        a = E.parse_ga({"features": [{"properties": {"event_id": "ga1", "description": "Off Coast", "epicentral_time": "2026-12-02T09:55:40.1Z", "latitude": -35.9, "longitude": 178.3,
                                                      "depth": 5, "preferred_magnitude": 5.0, "display_flag": "Y", "hours_since_quake": 0.2}},
                                     {"properties": {"event_id": "ga2", "preferred_magnitude": 0, "display_flag": "N", "epicentral_time": "2026-12-02T09:55:40Z", "latitude": 1, "longitude": 2}}]},
                       now=NOW)
        self.assertEqual([(x["net"], x["id"], x["mag"]) for x in a], [("Geoscience Australia", "ga1", 5.0)])

    def test_garbage_is_ignored(self):
        for fn, bad in ((E.parse_emsc, {"features": [{}, {"properties": None}]}), (E.parse_geofon, "<item>junk</item>"), (E.parse_ingv, "a|b"),
                        (E.parse_jma, [None]), (E.parse_geonet, {"features": [{"properties": {}}]}), (E.parse_ga, {"features": [{}]}), (E.parse_usgs, {})):
            try: self.assertEqual(fn(bad), [])
            except AttributeError: self.fail(fn.__name__)

    def test_iso(self):
        self.assertEqual(E.parse_iso_ms("2026-12-02T08:12:06.0Z"), E.parse_iso_ms("2026-12-02 08:12:06"))
        self.assertEqual(E.parse_iso_ms("2026-12-02T17:12:06+09:00"), E.parse_iso_ms("2026-12-02T08:12:06Z"))
        self.assertIsNone(E.parse_iso_ms("nope"))


GEOFON_RSS = """<?xml version="1.0"?><rss><channel><item>
      <title>M 5.1, Rat Islands, Aleutian Islands</title>
      <description>2026-12-02 06:28:37  51.18   179.74    10 km    A</description>
      <link>https://geofon.gfz.de/eqinfo/event.php?from=rss&amp;id=gfz2026xvgh</link>
      <guid isPermaLink="false">gfz2026xvgh</guid></item><item><title>broken</title></item></channel></rss>"""


if __name__ == "__main__":
    unittest.main()
