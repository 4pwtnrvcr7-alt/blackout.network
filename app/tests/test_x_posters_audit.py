"""Dec 2 2026 audit of the UFO and /wire X posters (Matt pt311u: "No tags. Double check."): hashtags always present (>= 5), every tag passes Matt's
hard tag guard, and no post ever carries a URL or bare domain (X bills $0.015 plain vs $0.20 with a link)."""
import os, re, sys, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import ufo_x_poster as U
import wire_x_poster as W
import x_tag_guard as XG
from tests.test_ufo_x_poster import item as ufo_item, SIGN as USIGN, BASE
from tests.test_wire_x_poster import item as wire_item, ALL18

TAG_RX = re.compile(r"(?<!\w)#[A-Za-z][A-Za-z0-9]*")
URLISH = re.compile(r"https?://|www\.|[A-Za-z0-9]\.[A-Za-z]{2,}", re.I)


class UfoAudit(unittest.TestCase):
    CASES = [("Glowing orb hovers over Lancaster, Pennsylvania residents say", "Lancaster, PA, USA"), ("Triangle craft filmed over Phoenix", "Phoenix, AZ, USA"),
             ("Lights over Sydney harbour", "Sydney, NSW, Australia"), ("Mystery object seen", ""), ("Mystery object seen", None),
             ("Footage at nuforc.org and https://x.co/abc shows disc, visit www.ufo.com", "Roswell, NM, USA"), ("Orb near St.Louis posted on reddit.com/r/ufos", "St.Louis, MO, USA"),
             ("X" * 400, "Lancaster, PA, USA")]

    def test_hashtags_always_present_and_no_links(self):
        for title, loc in self.CASES:
            t = U.build_text(title, loc); tg = TAG_RX.findall(t)
            self.assertTrue(5 <= len(tg) <= 8, t)
            for tag in ("#UFO", "#UAP", "#Alien", "#Extraterrestrial", "#ET"):
                self.assertIn(tag, tg)
            self.assertNotIn("#latest", {x.lower() for x in tg})
            self.assertTrue(all(x[1:2].isupper() for x in tg), tg)
            self.assertTrue(t.endswith(USIGN)); self.assertTrue(U.text_ok(t), t); self.assertLessEqual(len(t), 280)
            body = t[: -len(USIGN)].rstrip() if t.endswith(USIGN) else t
            self.assertFalse(URLISH.search(body), t); self.assertNotIn("http", t)
            self.assertFalse(re.search(r"blackout\.network", body, re.I))

    def test_text_ok_refuses_missing_tags_and_any_domain(self):
        good = U.build_text("Glowing orb over Lancaster", "Lancaster, PA, USA"); self.assertTrue(U.text_ok(good))
        self.assertFalse(U.text_ok("Glowing orb over Lancaster\n\n" + USIGN))
        for bad in ("see nuforc.org", "x.co/a", "https://t.co/x", "www.x.org", "reddit.com/r/ufos"):
            self.assertFalse(U.text_ok(good.replace("Glowing orb", bad + " Glowing orb")), bad)


class WireAudit(unittest.TestCase):
    def test_hashtags_5_to_7_guarded_for_all_categories(self):
        for i, k in enumerate(ALL18, 1):
            it = wire_item(i, k=k, r=6)
            tg = W.hashtags(it)
            self.assertTrue(5 <= len(tg) <= 7, (k, tg))
            for x in tg: self.assertTrue(XG.ok_tag(x.lstrip("#")), (k, x))
            self.assertEqual(len(tg), len({x.lower() for x in tg}))

    def test_overlong_location_tags_are_replaced_not_posted(self):
        # live audit finding: #WesternUSArcticOffshore / #NationalWeatherService broke Matt's tag guard (single words <= 18 chars, allowlisted compounds)
        it = wire_item(1, k="weather", r=6, loc="Western US Arctic Offshore, Alaska, USA",
                       h="Heavy Freezing Spray Warning issued for Western US Arctic Offshore",
                       s="The National Weather Service in Fairbanks AK issued a Heavy Freezing Spray Warning",
                       tg=["#WesternUSArcticOffshore", "#SevereWeather", "#NWS", "#WeatherAlert", "#Weather", "#NationalWeatherService", "#StormWatch"])
        tg = W.hashtags(it)
        self.assertNotIn("#WesternUSArcticOffshore", tg); self.assertNotIn("#NationalWeatherService", tg)
        self.assertTrue(5 <= len(tg) <= 7, tg)
        for want in ("#Alaska", "#Arctic", "#USA"): self.assertIn(want, tg)
        self.assertNotIn("#Fairbanks", tg)   # NWS office city, not the warned area
        for x in tg: self.assertTrue(XG.ok_tag(x.lstrip("#")) or XG.ok_place_tag(x.lstrip("#")), x)

    def test_missing_tags_are_rebuilt_to_at_least_5(self):
        for tg in ([], ["#A1"], None):
            it = wire_item(1, k="politics", r=6, tg=[]); it["tg"] = tg or []
            self.assertTrue(5 <= len(W.hashtags(it)) <= 7)

    def test_composed_post_has_5_to_7_tags_and_zero_links(self):
        for i, k in enumerate(ALL18, 1):
            it = wire_item(i, k=k, r=6, s="Details at www.bank.com/help and https://x.co/a. Reuters.com reported more.", src=["reuters.com", "BBC News"])
            t, how = W.compose(it, W.cfg({"WIRE_X_AI": "0"}), W.new_state())
            self.assertIsNotNone(t, k)
            tg = TAG_RX.findall(t)
            self.assertTrue(5 <= len(tg) <= 7, (k, t)); self.assertTrue(W.text_ok(t, 600), (k, t))
            self.assertFalse(W.has_link(t), (k, t)); self.assertNotIn("http", t.lower()); self.assertTrue(t.endswith(USIGN))

    def test_wire_daily_cap_day_is_the_et_calendar_day(self):
        from datetime import datetime, timezone
        ts = lambda *a: datetime(*a, tzinfo=timezone.utc).timestamp()
        self.assertEqual(W.et_day(ts(2026, 12, 3, 4, 30)), "2026-12-02")      # 11:30 PM ET Dec 2 (EST)
        self.assertEqual(W.et_day(ts(2026, 12, 3, 5, 30)), "2026-12-03")
        self.assertEqual(W.et_day(ts(2026, 7, 4, 3, 30)), "2026-07-03")       # EDT



class LatestBanned(unittest.TestCase):
    def test_no_poster_emits_latest(self):
        import eq_x_poster as E
        from tests.test_eq_x_poster import ev
        eq = E.build_text(ev(place="Off West Coast of Sumatra, Indonesia"))
        ufo = U.build_text("Glowing orb hovers over Lancaster", "Lancaster, PA, USA")
        wire_tg = W.hashtags(wire_item(1, k="weather", r=6, loc="Western US Arctic Offshore, Alaska, USA",
                                       tg=["#WesternUSArcticOffshore", "#SevereWeather", "#NWS", "#WeatherAlert", "#Weather", "#NationalWeatherService", "#Latest"]))
        for label, text in (("eq", eq), ("ufo", ufo), ("wire", " ".join(wire_tg))):
            self.assertNotRegex(text, r"(?i)(?<!\w)#[Ll]atest\b", (label, text))
        self.assertNotIn("#WesternUSArcticOffshore", wire_tg)
        self.assertNotIn("#NationalWeatherService", wire_tg)
        for want in ("#Alaska", "#Arctic"): self.assertIn(want, wire_tg)
        self.assertTrue(5 <= len(wire_tg) <= 7, wire_tg)
        for x in wire_tg: self.assertTrue(XG.ok_tag(x.lstrip("#")), x)


class UfoQuality(unittest.TestCase):
    MATT = "I update this old post with a new video if anyone is interested: UFO At Comet 67P Churyumov Gerasimenko, Sept 2014"

    def test_first_person_and_archive_year_are_skipped(self):
        self.assertFalse(U.quality_ok({"title": self.MATT}))
        self.assertFalse(U.quality_ok(self.MATT))
        for title in ("I found a strange light over the lake last night", "My UFO sighting from the backyard camera",
                      "Check out my new footage of a disc over Phoenix", "If anyone is interested here is the video of the orb",
                      "UFO At Comet 67P Churyumov Gerasimenko, Sept 2014", "Classic flying saucer photo, 2015"):
            self.assertFalse(U.quality_ok({"title": title}), title)

    def test_current_news_headlines_still_pass(self):
        for title in ("Glowing orb hovers over Lancaster, Pennsylvania residents say",
                      "Pentagon releases new UAP files to Congress",
                      "Triangle craft filmed over Phoenix during air show"):
            self.assertTrue(U.quality_ok({"title": title}), title)

    def test_poll_skips_the_2014_self_post_and_does_not_tweet_it(self):
        from tests.test_ufo_x_poster import Env, FakeX, item, NOW
        e = Env(); x = FakeX()
        dummy = item(title="Seed story about a glowing orb over town", minutes_ago=200)
        r0 = U.poll_once(requests=x, env=e.env, now=NOW - 3600, feeds={"ufo_test": [dummy]})   # first boot: seed, post nothing
        self.assertEqual(r0["posted"], [])
        r = U.poll_once(requests=x, env=e.env, now=NOW, feeds={"ufo_test": [item(title=self.MATT, link="https://ex.test/old-2014", minutes_ago=20)]})
        sent = [c[1].get("json", {}).get("text") for c in x.calls if c[0].endswith("/2/tweets")]
        self.assertEqual(sent, [], (r, sent))
        self.assertGreaterEqual(r["skipped"], 1)
        e.close()



if __name__ == "__main__":
    unittest.main()
