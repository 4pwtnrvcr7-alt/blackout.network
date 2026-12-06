"""Dec 2 2026 7 PM Evening Brief defects Matt found: quake photo (not hurricane) over a quake story, stale 3-day-old story, broken weather chart <img>.
Run: cd app && NEWSLETTER_NO_WORKER=1 python3 -m unittest tests.test_nl_dec2_defects -v"""
import unittest.mock, json, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# isolate newsletter.py from the repo/box files exactly like test_newsletter_analysis does (setdefault: whichever module imports first wins, both are safe)
_TMP = tempfile.mkdtemp(prefix="nldec2_")
for _k, _v in {"NEWSLETTER_DB": "nl.db", "NEWSLETTER_SRC_DB": "src.db", "NEWSLETTER_CONFIG": "nl_config.json", "NEWSLETTER_OUTBOX": "outbox",
               "NEWSLETTER_ENV": "creds/newsletter.env", "NEWSLETTER_PASSFILE": "PASS.txt", "NEWSLETTER_LOG": "nl.log", "NEWSLETTER_BO_CONFIG": "bo.json"}.items():
    os.environ.setdefault(_k, os.path.join(_TMP, _v))
os.environ["NEWSLETTER_NO_WORKER"] = "1"; os.environ["NEWSLETTER_SECRET"] = "x" * 40
os.makedirs(os.path.dirname(os.environ["NEWSLETTER_ENV"]), exist_ok=True)
if not os.path.exists(os.environ["NEWSLETTER_CONFIG"]):
    open(os.environ["NEWSLETTER_CONFIG"], "w").write(json.dumps({"live_sending_approved": False, "base_url": "https://blackout.network"}))
import newsletter as N, newsletter_v4 as V4, nlwx
from tests.test_newsletter_v5_weather_crime import wx

V4.LOG = "/tmp/nlfix/_nl_image_log_test.json"   # never touch the box image log
C = {"base_url": "https://blackout.network"}
def issue(day=2):
    return {"end": datetime(2026, 12, day, 0, 0, tzinfo=timezone.utc), "slot": "evening"}

class SectionPhoto(unittest.TestCase):
    def setUp(self):   # these test the topic matching of the catalog, not the pre-ledger history (nl_images.SEEDED) -> a fresh ledger with nothing used
        import tempfile, nl_images, image_ledger
        self._t = tempfile.TemporaryDirectory(); image_ledger._DB.clear()
        self._p = [unittest.mock.patch.dict(os.environ, {"BN_IMAGE_LEDGER": os.path.join(self._t.name, "l.db")}), unittest.mock.patch.object(nl_images, "SEEDED", set())]
        for p in self._p: p.start()
    def tearDown(self):
        import image_ledger
        for p in self._p: p.stop()
        image_ledger._DB.clear(); self._t.cleanup()
    def kinds(self):
        return {im["name"]: im.get("kind") for im in V4.pool()["hazards"]}
    def test_quake_lead_gets_quake_photo_every_issue(self):
        k = self.kinds(); self.assertGreaterEqual(sum(1 for v in k.values() if v == "quake"), 3)
        for d in range(1, 29):
            im = V4.pick("hazards", issue(d), C, lead={"title": "A magnitude 7.5 quake near Alaska's Rat Islands triggers a brief tsunami warning"})
            self.assertEqual(k[im["src"].rsplit("/", 1)[1]], "quake", im)
    def test_storm_and_fire_leads(self):
        k = self.kinds()
        for t, want in (("Hurricane Melissa makes landfall", "storm"), ("Typhoon hits Luzon", "storm"), ("Wildfire forces evacuations in Oregon", "fire")):
            im = V4.pick("hazards", issue(), C, lead={"title": t}); self.assertEqual(k[im["src"].rsplit("/", 1)[1]], want, t)
    def test_hurricane_photo_never_on_non_storm_lead(self):
        k = self.kinds()
        for t in ("Magnitude 6.8 earthquake Chiapas, Mexico", "Flood waters rise in Spain", "Volcano erupts in Indonesia", "Something else entirely"):
            for d in range(1, 15):
                im = V4.pick("hazards", issue(d), C, lead={"title": t}); name = im["src"].rsplit("/", 1)[1]
                self.assertNotEqual(k.get(name), "storm", (t, name)); self.assertNotEqual(k.get(name), "fire", (t, name))
    def test_unmatched_hazard_uses_earth_still(self):
        im = V4.pick("hazards", issue(), C, lead={"title": "Flood waters rise in Spain"}); self.assertTrue(im["src"].endswith("planet-d.jpg"))
    def test_every_pool_image_has_a_kind_and_file(self):
        for im in V4.pool()["hazards"]:
            self.assertIn(im.get("kind"), ("quake", "storm", "fire"), im["name"])
            self.assertTrue(os.path.exists(os.path.join(os.path.dirname(V4.__file__), "theme_static", "media", im["name"] + ".b64")))
            self.assertRegex(im["license"], r"(?i)public domain|cc0|cc by")
    def test_non_hazard_topics_unchanged(self):
        self.assertTrue(V4.pick("war", issue(), C)["src"].rsplit("/", 1)[1].startswith("nlwar"))

class Recency(unittest.TestCase):
    END = datetime(2026, 12, 2, 23, 0, tzinfo=timezone.utc)
    def it(self, cid, hours_old, **kw):
        d = {"cluster_id": cid, "title": cid, "rank": 6, "when": self.END - timedelta(hours=hours_old), "first_seen": self.END - timedelta(hours=1)}; d.update(kw); return d
    def test_three_day_old_story_excluded_even_if_first_seen_is_fresh(self):
        iss = {"end": self.END, "main": [self.it("quake_nov29", 68), self.it("fresh", 5)], "notable": [self.it("old2", 40)], "politics": [], "near": [], "developing": []}
        dropped = N.apply_recency_floor(iss, {})
        self.assertEqual([i["cluster_id"] for i in iss["main"]], ["fresh"]); self.assertEqual(iss["notable"], [])
        self.assertEqual({d[1] for d in dropped}, {"quake_nov29", "old2"}); self.assertTrue(iss["stale"])
    def test_edges(self):
        iss = {"end": self.END, "main": [self.it("a", 23.9), self.it("b", 24.5)], "developing": [self.it("d1", 20), self.it("d2", 50)], "updates": [self.it("u", 100)],
               "follow": [self.it("f", 100)]}
        N.apply_recency_floor(iss, {})
        self.assertEqual([i["cluster_id"] for i in iss["main"]], ["a"]); self.assertEqual([i["cluster_id"] for i in iss["developing"]], ["d1"])
        self.assertEqual(len(iss["updates"]), 1); self.assertEqual(len(iss["follow"]), 1)   # updates + followed stories are exempt
    def test_unknown_time_kept_and_followed_kept(self):
        iss = {"end": self.END, "main": [self.it("n", 0, when=None), self.it("fol", 90, followed=True)]}
        N.apply_recency_floor(iss, {}); self.assertEqual(len(iss["main"]), 2)
    def test_config_default_is_36h(self):
        self.assertEqual(N.DEFAULTS["story_max_age_hours"] if hasattr(N, "DEFAULTS") else N.cfg()["story_max_age_hours"], 36)

class WeatherChart(unittest.TestCase):
    ISS = {"weather": None, "end": datetime(2026, 11, 27, 20, tzinfo=timezone.utc), "slot": "evening"}
    def html(self):
        return "".join(V4._weather(dict(self.ISS, weather=wx()), C))
    def test_chart_img_present_when_server_can_draw_it(self):
        h = self.html(); self.assertIn("/nlwx/", h); self.assertIn("Hour-by-hour chart", h)
    def test_no_broken_img_when_chart_cannot_be_served(self):
        orig = nlwx.handle_get
        try:
            nlwx.handle_get = lambda path, qs=None: (404, b"not found", "text/plain")
            h = self.html(); self.assertNotIn("/nlwx/", h); self.assertNotIn("Hour-by-hour chart", h); self.assertIn("Full forecast from", h)
            nlwx.handle_get = lambda path, qs=None: (200, b"<html>not a png</html>", "image/png")
            self.assertNotIn("/nlwx/", self.html())
        finally: nlwx.handle_get = orig
    def test_no_secret_means_no_chart_img(self):
        old = os.environ.pop("NEWSLETTER_SECRET")
        try:
            orig = N.env; N.env = lambda *a, **k: {}
            try: self.assertNotIn("/nlwx/", self.html())
            finally: N.env = orig
        finally: os.environ["NEWSLETTER_SECRET"] = old

if __name__ == "__main__": unittest.main()
