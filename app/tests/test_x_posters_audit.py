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
            self.assertGreaterEqual(len(tg), 5, t)
            for want in BASE.split(): self.assertIn(want, tg, t)
            self.assertTrue(t.endswith(USIGN)); self.assertTrue(U.text_ok(t), t); self.assertLessEqual(len(t), 280)
            self.assertFalse(URLISH.search(t.replace("Blackout Network.", "")), t); self.assertNotIn("http", t)
            self.assertFalse(re.search(r"blackout\.network", t, re.I))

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
                       tg=["#WesternUSArcticOffshore", "#SevereWeather", "#NWS", "#WeatherAlert", "#Weather", "#NationalWeatherService", "#StormWatch"])
        tg = W.hashtags(it)
        self.assertNotIn("#WesternUSArcticOffshore", tg); self.assertNotIn("#NationalWeatherService", tg)
        self.assertTrue(5 <= len(tg) <= 7, tg); self.assertIn("#Alaska", tg)
        for x in tg: self.assertTrue(XG.ok_tag(x.lstrip("#")), x)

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


if __name__ == "__main__":
    unittest.main()
