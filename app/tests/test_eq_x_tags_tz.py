"""Dec 2 2026 (Matt pt311u: "No tags. Double check."): every earthquake post carries 5-7 hashtags with zero links, and every feed's origin time
lands on the right America/New_York wall clock (Geoscience Australia regression: Sumatra 8:17 AM ET was posted as 3:17 PM ET)."""
import os, re, sys, tempfile, unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import eq_x_poster as E
from tests.test_eq_x_poster import NOW, ev, FakeX, GEOFON_RSS

TAG_RX = re.compile(r"(?<!\w)#[A-Za-z][A-Za-z0-9]*")
URLISH = re.compile(r"https?://|www\.|[A-Za-z0-9]\.[A-Za-z]{2,}", re.I)


def utc_ms(y, mo, d, h, mi, s=0): return int(datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc).timestamp() * 1000)


SUMATRA = dict(id="ga2026sumatra", net="Geoscience Australia", mag=5.0, place="Off West Coast of Sumatra, Indonesia", lat=-0.6, lon=99.9, depth_km=103.3,
               felt=None, cdi=None, mmi=None, tsunami=0, alert=None, time=utc_ms(2026, 12, 2, 13, 17, 36))


def body(t): return t.replace(E.SIGNOFF, "")      # the sign-off "Blackout Network." is plain words; everything else must be link-free


class Hashtags(unittest.TestCase):
    def test_sumatra_post_has_location_and_subject_tags(self):
        t = E.build_text(ev(**{k: v for k, v in SUMATRA.items() if k != "time"}, ) | {"time": SUMATRA["time"]})
        tg = TAG_RX.findall(t)
        self.assertTrue(5 <= len(tg) <= 7, t)
        for want in ("#Sumatra", "#Indonesia", "#Earthquake"): self.assertIn(want, tg)
        self.assertEqual(tg[:2], ["#Sumatra", "#Indonesia"])
        self.assertIn("Occurred Dec 2 at 8:17 AM ET", t)
        self.assertTrue(E.text_ok(t)); self.assertLessEqual(len(t), 280); self.assertFalse(URLISH.search(body(t)), t)

    def test_every_post_has_5_to_7_tags_including_earthquake_for_every_place_shape(self):
        places = ["33 km WSW of Nanwalek, Alaska", "Off West Coast of Sumatra, Indonesia", "Offshore Vanuatu", "Kuril Islands", "Aleutian Islands",
                  "Central Mid Atlantic Ridge", "Hokkaido, Japan Region", "Off the east Coast of Aomori Prefecture, Japan", "22 km SE of Tonopah, Nevada",
                  "Molucca Sea", "Panama", "Unknown location", "", None, "Mexico, 38 km SW of Tuxtla Guti\u00e9rrez", "South Sandwich Islands region",
                  "Off North Coast of North Island, New Zealand", "Coastal United States of America, 25 km W of Ferndale", "5 km N of blackout.network",
                  "visit www.evil.com now", "St.Helena", "https://x.co/a", "1234 km NNW of " + "Extraordinarily Long Place Name, " * 6, "\u6771\u4eac", "12345"]
        for pl in places:
            for kw in ({}, {"tsunami": 1, "alert": "orange", "felt": 12000, "cdi": 6.1}):
                t = E.build_text(ev(place=pl, **kw)); tg = TAG_RX.findall(t)
                self.assertTrue(5 <= len(tg) <= 7, (pl, t)); self.assertIn("#Earthquake", tg, (pl, t))
                self.assertEqual(len(tg), len({x.lower() for x in tg}), t)
                self.assertTrue(E.text_ok(t), (pl, t)); self.assertLessEqual(len(t), 280)
                self.assertFalse(E.has_link(t), (pl, t)); self.assertNotIn("http", t); self.assertNotIn("www.", t)
                self.assertFalse(URLISH.search(body(t)), (pl, t))
                for x in tg: self.assertLessEqual(len(x) - 1, 18, x)

    def test_tsunami_tag_only_when_flagged(self):
        self.assertNotIn("#Tsunami", E.build_text(ev(tsunami=0)))
        t = E.build_text(ev(tsunami=1)); self.assertIn("#Tsunami", t); self.assertIn("#Earthquake", t)

    def test_location_parsing(self):
        P = E.place_hashtags
        self.assertEqual(P("Off West Coast of Sumatra, Indonesia"), ["Sumatra", "Indonesia"])
        self.assertEqual(P("21 km W of Pariaman, Indonesia"), ["Pariaman", "Indonesia"])
        self.assertEqual(P("22 km SE of Tonopah, Nevada"), ["Tonopah", "Nevada", "USA"])
        self.assertEqual(P("Kermadec Islands, New Zealand"), ["Kermadec", "NewZealand"])
        self.assertEqual(P("Off the east Coast of Aomori Prefecture, Japan"), ["Aomori", "Japan"])
        self.assertEqual(P("Unknown location"), []); self.assertEqual(P(None), [])
        for pl in ("Western US Arctic Offshore, Alaska, USA", "Papua New Guinea", "Democratic Republic of the Congo"):
            for x in P(pl): self.assertRegex(x, r"^[A-Za-z][A-Za-z0-9]{1,17}$")

    def test_text_ok_demands_tags_and_refuses_links(self):
        good = E.build_text(ev()); self.assertTrue(E.text_ok(good))
        no_tags = "M5.2 Earthquake \u2014 X\n\nOccurred Dec 1 at 9:57 PM ET.\n\n" + E.SIGNOFF
        self.assertFalse(E.text_ok(no_tags))                                                  # the exact bug Matt saw
        self.assertFalse(E.text_ok(good.replace("#Earthquake", "#Earthquake #A1 #B1 #C1")))   # more than 7
        for bad in ("see bbc.com", "x.co/a", "https://t.co/x", "www.x.org", "blackout.network", "Mirror.xyz/abc"):
            self.assertFalse(E.text_ok(good.replace("Occurred", bad + " Occurred")), bad)

    def test_live_poll_posts_tags_end_to_end(self):
        d = tempfile.mkdtemp(); env = {"EQ_X_ENABLED": "1", "EQ_X_STATE": os.path.join(d, "s.json"), "EQ_X_IMAGE": os.path.join(d, "c.jpg"), "EQ_X_MIN_MAG": "5.0"}
        with open(env["EQ_X_IMAGE"], "wb") as f: f.write(b"\xff\xd8\xff" + b"0" * 2000)
        live = dict(env, X_API_KEY="k", X_API_SECRET="s", X_ACCESS_TOKEN="t", X_ACCESS_TOKEN_SECRET="ts")
        x = FakeX(); E.poll_once(x, live, NOW, [])                                            # first boot seeds
        e = ev(**{k: v for k, v in SUMATRA.items() if k != "time"}); e["time"] = int((NOW - 600) * 1000)
        r = E.poll_once(x, live, NOW + 60, [e])
        sent = [c[1]["json"]["text"] for c in x.calls if c[0].endswith("/2/tweets")]
        self.assertEqual(len(sent), 1, r)
        self.assertTrue(5 <= len(TAG_RX.findall(sent[0])) <= 7 and "#Earthquake" in sent[0] and "#Sumatra" in sent[0], sent[0])
        self.assertFalse(URLISH.search(body(sent[0])))


class FeedTimestamps(unittest.TestCase):
    """Dec 2 2026 is EST (UTC-5): 13:17:36 UTC must read 8:17 AM ET from every feed."""
    WANT = "Dec 2 at 8:17 AM ET"

    def test_usgs(self):
        f = {"id": "us1", "properties": {"mag": 5.0, "time": utc_ms(2026, 12, 2, 13, 17, 36), "type": "earthquake", "place": "x, Indonesia"}, "geometry": {"coordinates": [99.9, -0.6, 103]}}
        self.assertEqual(E.fmt_when(E.event_from_feature(f)["time"]), self.WANT)

    def test_emsc(self):
        for ts in ("2026-12-02T13:17:36.0Z", "2026-12-02T13:17:36Z"):
            js = {"features": [{"id": "1", "geometry": {"coordinates": [99.9, -0.6, -103]},
                                "properties": {"time": ts, "flynn_region": "SOUTHERN SUMATRA, INDONESIA", "lat": -0.6, "lon": 99.9, "depth": 103, "evtype": "ke", "mag": 5.0, "unid": "u"}}]}
            self.assertEqual(E.fmt_when(E.parse_emsc(js)[0]["time"]), self.WANT, ts)

    def test_geofon(self):
        rss = GEOFON_RSS.replace("2026-12-02 06:28:37", "2026-12-02 13:17:36")
        self.assertEqual(E.fmt_when(E.parse_geofon(rss)[0]["time"]), self.WANT)

    def test_ingv(self):
        txt = ("#EventID|Time|Latitude|Longitude|Depth/Km|Author|Catalog|Contributor|ContributorID|MagType|Magnitude|MagAuthor|EventLocationName|EventType\n"
               "1|2026-12-02T13:17:36.49|42.0|13.0|10|a||||ML|5.0|--|Central Italy|earthquake\n")
        self.assertEqual(E.fmt_when(E.parse_ingv(txt)[0]["time"]), self.WANT)

    def test_jma_jst_offset(self):
        js = [{"eid": "1", "at": "2026-12-02T22:17:36+09:00", "en_anm": "Tokyo Bay", "cod": "+35.0+139.0-10000/", "mag": "5.0"}]    # JST = UTC+9
        e = E.parse_jma(js); self.assertEqual(e[0]["time"], utc_ms(2026, 12, 2, 13, 17, 36)); self.assertEqual(E.fmt_when(e[0]["time"]), self.WANT)

    def test_geonet(self):
        g = E.parse_geonet({"features": [{"geometry": {"coordinates": [175.1, -40.75]}, "properties": {"publicID": "n1", "time": "2026-12-02T13:17:36.327Z", "depth": 25, "magnitude": 5.0,
                                                                                                      "locality": "20 km south-west of Levin", "quality": "best"}}]})
        self.assertEqual(E.fmt_when(g[0]["time"]), self.WANT)

    def test_dst_summer_uses_edt(self):
        self.assertEqual(E.fmt_when(utc_ms(2026, 7, 4, 13, 17, 36)), "Jul 4 at 9:17 AM ET")

    def ga(self, epi, hours_since, created=None):
        p = {"event_id": "ga1", "description": "Off West Coast of Sumatra, Indonesia", "epicentral_time": epi, "latitude": -0.6, "longitude": 99.9, "depth": 103.3,
             "preferred_magnitude": 5.0, "display_flag": "Y", "hours_since_quake": hours_since}
        if created: p["event_creation_time"] = created
        return {"features": [{"properties": p}]}

    def test_ga_regression_local_clock_labelled_z_becomes_true_et(self):
        # THE BUG: GA lists the epicentre's LOCAL wall clock (Sumatra UTC+7) with a Z. Read as UTC it printed 3:17 PM ET for an 8:17 AM ET quake.
        now = utc_ms(2026, 12, 2, 15, 17, 36) / 1000.0
        e = E.parse_ga(self.ga("2026-12-02T20:17:36.0Z", 2.0), now=now)[0]
        self.assertEqual(e["time"], utc_ms(2026, 12, 2, 13, 17, 36))
        self.assertEqual(E.fmt_when(e["time"]), "Dec 2 at 8:17 AM ET")
        self.assertNotIn("3:17 PM", E.fmt_when(e["time"]))
        self.assertIn("Occurred Dec 2 at 8:17 AM ET", E.build_text(e))
        self.assertEqual(E.fmt_when(E.parse_iso_ms("2026-12-02T20:17:36.0Z")), "Dec 2 at 3:17 PM ET")      # what the old code printed

    def test_ga_every_local_offset_snaps_to_true_utc(self):
        true = utc_ms(2026, 12, 2, 13, 17, 36)
        for off in (7, 8, 12, -10, -6, -5, -3, -12, 11, 0, 5, 9):
            raw = datetime.fromtimestamp(true / 1000 + off * 3600, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.0Z")
            e = E.parse_ga(self.ga(raw, 1.5), now=true / 1000.0 + 5400)
            self.assertEqual(e[0]["time"], true, off)

    def test_ga_falls_back_to_creation_time_without_hours_since(self):
        e = E.parse_ga(self.ga("2026-12-02T20:17:36.0Z", None, created="2026-12-02T13:21:05Z"), now=utc_ms(2026, 12, 2, 15, 0) / 1000.0)
        self.assertEqual(E.fmt_when(e[0]["time"]), self.WANT)

    def test_ga_without_any_true_clock_is_dropped_not_guessed(self):
        self.assertEqual(E.parse_ga(self.ga("2026-12-02T20:17:36.0Z", None)), [])
        self.assertEqual(E.parse_ga(self.ga("2026-12-02T20:17:36.0Z", "junk")), [])

    def test_future_dated_event_is_never_posted(self):
        d = tempfile.mkdtemp(); env = {"EQ_X_ENABLED": "1", "EQ_X_STATE": os.path.join(d, "s.json"), "EQ_X_IMAGE": os.path.join(d, "c.jpg"), "EQ_X_MIN_MAG": "5.0"}
        with open(env["EQ_X_IMAGE"], "wb") as f: f.write(b"\xff\xd8\xff" + b"0" * 2000)
        live = dict(env, X_API_KEY="k", X_API_SECRET="s", X_ACCESS_TOKEN="t", X_ACCESS_TOKEN_SECRET="ts")
        x = FakeX(); E.poll_once(x, live, NOW, [])
        r = E.poll_once(x, live, NOW + 60, [ev("fut", minutes_ago=-420)])         # 7 h in the future = a mis-parsed time zone
        self.assertEqual(len([c for c in x.calls if c[0].endswith("/2/tweets")]), 0, r)


if __name__ == "__main__":
    unittest.main()
