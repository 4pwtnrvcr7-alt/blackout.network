"""UFO / UAP -> X poster (Dec 2 2026, Matt t287u + t291u-t294u): text + hashtags, location hashtags, 10-card rotation that survives restarts,
first-boot seeding, dedupe, dry run, live path with a fake X, feed parsing and isolation."""
import os as _os0
_os0.environ['UFO_X_AI'] = '0'          # never call xAI from tests
import base64, io, json, os, re, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import ufo_x_poster as U
import x_attrib as AT

NOW = 1795000000.0
SIGN = "Live updates at blackout.network"
BASE = "#UFO #UAP #Alien #Extraterrestrial #ET"
SRC = {"id": "ufo_test", "name": "Test Outlet", "pure": True, "url": ""}
SRC2 = {"id": "ufo_other", "name": "Other Outlet", "pure": True, "url": ""}


def item(title="Glowing orb hovers over Lancaster, Pennsylvania residents say", link="https://ex.test/a1", minutes_ago=20, guid=None):
    return {"title": title, "link": link, "guid": guid or "", "pub": NOW - minutes_ago * 60, "summary": ""}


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
    def posts(self): return [kw for u, kw in self.calls if u.endswith("/2/tweets")]


class Env:
    """Isolated env + state file + a fixed feed list."""
    def __init__(self, **kw):
        self.dir = tempfile.mkdtemp()
        self.env = {"UFO_X_ENABLED": "1", "UFO_X_STATE": os.path.join(self.dir, "s.json"), "UFO_X_IMAGE_DIR": os.path.join(self.dir, "img"), "UFO_X_MIN_GAP_S": "0", "UFO_X_START_IDX": "0",
                    "X_API_KEY": "k", "X_API_SECRET": "s", "X_ACCESS_TOKEN": "t", "X_ACCESS_TOKEN_SECRET": "ts"}
        self.env.update(kw)
        self._orig = U.feed_sources
        U.feed_sources = lambda: [SRC, SRC2]
    def close(self): U.feed_sources = self._orig
    def poll(self, feeds, x=None, now=NOW, **kw):
        return U.poll_once(requests=x or FakeX(), env=self.env, now=now, feeds=feeds)
    def state(self):
        with open(self.env["UFO_X_STATE"]) as f: return json.load(f)


class Text(unittest.TestCase):
    def test_required_hashtags_and_signoff_always_present(self):
        t = U.build_text("Glowing orb hovers over Lancaster", "Lancaster, PA, USA")
        for tag in ("#UFO", "#UAP", "#Alien", "#Extraterrestrial", "#ET", "#Lancaster", "#Pennsylvania", "#USA"):
            self.assertIn(tag, t)
        self.assertNotRegex(t, r"(?i)(?<!\w)#[Ll]atest\b")
        self.assertTrue(t.endswith(SIGN)); self.assertTrue(U.text_ok(t)); self.assertLessEqual(len(t), 280)

    def test_location_hashtags_us_city_state_country(self):
        self.assertEqual(U.location_hashtags("Phoenix, AZ, USA"), ["Phoenix", "Arizona", "USA"])
        t = U.build_text("Lights over Phoenix", "Phoenix, AZ, USA")
        for tag in ("#UFO", "#UAP", "#Phoenix", "#Arizona", "#USA"): self.assertIn(tag, t)
        self.assertNotRegex(t, r"(?i)(?<!\w)#[Ll]atest\b")

    def test_location_hashtags_world_and_pascalcase(self):
        self.assertEqual(U.location_hashtags("London, England, United Kingdom"), ["London", "England", "UK"])
        self.assertEqual(U.location_hashtags("Mexico City, Mexico"), ["MexicoCity", "Mexico"])      # missing state skipped
        self.assertEqual(U.location_hashtags("S\u00e3o Paulo, S\u00e3o Paulo, Brazil"), ["SaoPaulo", "Brazil"])     # duplicate city/state collapsed
        self.assertEqual(U.location_hashtags("New York, NY, USA"), ["NewYork", "USA"])    # NY -> New York dup of city -> skipped
        self.assertEqual(U.location_hashtags("USA"), ["USA"])
        self.assertEqual(U.location_hashtags("Washington, DC, USA"), ["WashingtonDC", "DC", "USA"])
        for lab in (None, "", "Not listed", "Global"): self.assertEqual(U.location_hashtags(lab), [])
        for tag in U.location_hashtags("Winston-Salem, NC, USA") + U.location_hashtags("Port-au-Prince, Haiti"): self.assertRegex(tag, r"^[A-Za-z0-9]+$")

    def test_no_location_still_valid(self):
        t = U.build_text("Pentagon releases new files", None)
        self.assertIn(BASE, t); self.assertTrue(U.text_ok(t))

    def test_long_headline_trimmed_never_hashtags_never_over_280(self):
        for lab in (None, "Winston-Salem, NC, USA", "Port-au-Prince, Haiti", "Llanfairpwllgwyngyll, Wales, United Kingdom"):
            t = U.build_text("UFO " * 120, lab)
            self.assertLessEqual(len(t), 280, len(t)); self.assertTrue(U.text_ok(t))
            for tag in ("#UFO", "#UAP"): self.assertIn(tag, t)
            self.assertNotRegex(t, r"(?i)(?<!\w)#[Ll]atest\b")
            self.assertIn("\u2026", t.split("\n")[0])

    def test_no_url_or_dotted_domain_from_hostile_headline(self):
        for h in ("Read more at https://evil.com/x now", "www.evil.com ufo", "UFO over St.Helena", "from foo.com: lights", "U.S. Navy video of UAP", "blackout.network says"):
            t = U.build_text(h, "Lancaster, PA, USA")
            self.assertTrue(U.text_ok(t), t); self.assertNotIn("http", t); self.assertNotIn("www.", t)
            self.assertNotRegex(AT.without_signoff(t), r"[A-Za-z]\.[A-Za-z]")

    def test_headline_cleanup(self):
        h = U.clean_headline("UFO Sightings Daily: Metallic UFO Over Lancaster, Pennsylvania, UAP Sighting News. VIDEO!!!")
        self.assertEqual(h, "Metallic UFO Over Lancaster, Pennsylvania")
        self.assertNotRegex(U.clean_headline("Lights \U0001F47D over town"), r"[\U0001F300-\U0001FAFF]")

    def test_text_ok_rejects_bad(self):
        good = U.build_text("Lights", None)
        self.assertTrue(U.text_ok(good))
        self.assertFalse(U.text_ok(good.replace("#UFO ", "")))
        self.assertFalse(U.text_ok(good.replace("#ET", "")))
        self.assertFalse(U.text_ok(good + "x" * 300))
        self.assertFalse(U.text_ok("see https://x.co " + good))

    def test_ai_image_disclaimer_stripped_from_kansas_city_summary(self):
        # Live @BLKOUTNTW post 2128677178120573425 (9:26 PM ET Dec 3 2026) copied this feed caption into the body.
        t = U.build_text(
            "Fast blue lights streak across Kansas City sky in tight formation.",
            "Kansas City, MO, USA",
            "Above is an ai image to suggest what they saw.",
        )
        self.assertNotIn("ai image", t.lower())
        self.assertNotIn("suggest what they saw", t.lower())
        self.assertIn("#KansasCity", t); self.assertIn("#Missouri", t); self.assertIn("#USA", t)
        self.assertNotRegex(t, r"(?i)(?<!\w)#Kansas\b")
        for tag in ("#UFO", "#UAP", "#Alien", "#Extraterrestrial", "#ET"):
            self.assertIn(tag, t)
        self.assertTrue(U.text_ok(t), t)

    def test_authentic_photo_screenshot_filler_stripped(self):
        t = U.build_text(
            "Unidentified lights hover motionless over airport for hours",
            "Trelew, Argentina",
            "100% authentic photos, above screenshot added sharpness only. Witnesses watched the lights hang over the runway until dawn.",
        )
        self.assertNotIn("authentic", t.lower())
        self.assertNotIn("screenshot", t.lower())
        self.assertNotIn("sharpness", t.lower())
        self.assertIn("runway", t)
        self.assertTrue(U.text_ok(t), t)

    def test_kansas_city_missouri_does_not_emit_kansas_state_tag(self):
        self.assertEqual(U.location_hashtags("Kansas City, MO, USA", "lights over Kansas City"), ["KansasCity", "Missouri", "USA"])
        self.assertEqual(U.location_hashtags("Kansas City, KS, USA", "lights over Kansas City, Kansas"), ["KansasCity", "Kansas", "USA"])


W = ['crimson','amber','violet','cobalt','scarlet','emerald','copper','silver','golden','indigo','magenta','turquoise','ivory','obsidian','coral','jade','azure','ruby','onyx','pearl','slate']


class Cards(unittest.TestCase):
    def test_ten_cards_no_e_all_bundled_and_valid_jpeg(self):
        self.assertEqual(U.CARDS, list("abcdfghijk")); self.assertNotIn("e", U.CARDS)
        files = sorted(f for f in os.listdir(U.ASSETS) if f.endswith(".jpg.b64"))
        self.assertEqual(files, [f"ufo-x-card-{k}.jpg.b64" for k in U.CARDS])
        d = tempfile.mkdtemp()
        for k in U.CARDS:
            p = U.card_path(k, d); b = open(p, "rb").read()
            self.assertEqual(b[:3], b"\xff\xd8\xff"); self.assertTrue(40_000 < len(b) < 200_000, (k, len(b)))
            try:
                from PIL import Image
                self.assertEqual(Image.open(io.BytesIO(b)).size, (1024, 1024))
            except ImportError: pass

    def test_new_state_start_is_time_derived_not_always_card_a(self):
        starts = {U.start_idx({}, NOW + i * 1800) for i in range(10)}
        self.assertEqual(starts, set(range(10)))
        self.assertEqual(U.start_idx({"UFO_X_START_IDX": "13"}, NOW), 3)

    def test_round_robin_full_cycle_and_never_back_to_back(self):
        st = {"card_idx": 0}; seq = []
        for _ in range(25): seq.append(U.next_card(st)); U.advance_card(st)
        self.assertEqual(seq[:10], U.CARDS); self.assertEqual(seq[10:20], U.CARDS)
        self.assertTrue(all(a != b for a, b in zip(seq, seq[1:])))

    def test_rotation_survives_restart_via_state_file(self):
        e = Env()
        try:
            e.poll({"ufo_test": [], "ufo_other": []})                                     # first boot
            sent = []
            for i in range(13):
                x = FakeX()
                e.poll({"ufo_test": [item(f"{W[i]} {W[i+1]} spotted", f"https://ex.test/n{i}")], "ufo_other": []}, x=x)
                sent += [c for c in e.state()["events"] if c["status"] == "posted"][-1:]
                # a restart between every poll == a new poll_once reading the state file; the index must come from the file
            cards = [r["card"] for r in e.state()["events"] if r["status"] == "posted"]
            self.assertEqual(len(cards), 13)
            self.assertEqual(cards[:10], U.CARDS); self.assertEqual(cards[10:], U.CARDS[:3])
            self.assertEqual(e.state()["card_idx"], 3)
        finally: e.close()


class Poll(unittest.TestCase):
    def test_first_boot_seeds_everything_and_posts_nothing(self):
        e = Env()
        try:
            x = FakeX()
            r = e.poll({"ufo_test": [item(), item("Another fresh sighting over Boise Idaho tonight", "https://ex.test/a2")], "ufo_other": [item("Triangle craft seen Leeds England sky", "https://o.test/1")]}, x=x)
            self.assertEqual(r["seeded"], 3); self.assertEqual(x.calls, []); self.assertEqual(r["posted"], [])
            self.assertEqual(e.state()["card_idx"], 0)
            r2 = e.poll({"ufo_test": [item(), item("Another fresh sighting over Boise Idaho tonight", "https://ex.test/a2")], "ufo_other": [item("Triangle craft seen Leeds England sky", "https://o.test/1")]}, x=x)
            self.assertEqual(x.calls, []); self.assertEqual(r2["posted"], [])
        finally: e.close()

    def test_new_item_posts_once_with_card_and_dedupes(self):
        e = Env()
        try:
            e.poll({"ufo_test": [item("Old story about Roswell archive files", "https://ex.test/old")], "ufo_other": []})
            x = FakeX(); new = item("Glowing orb hovers over Lancaster, Pennsylvania residents say", "https://ex.test/new")
            r = e.poll({"ufo_test": [new], "ufo_other": []}, x=x)
            self.assertEqual(len(r["posted"]), 1); self.assertEqual(len(x.posts()), 1)
            body = x.posts()[0]["json"]["text"]
            self.assertTrue(U.text_ok(body), body); self.assertIn("#UAP", body); self.assertEqual(r["cards"], ["a"])
            self.assertTrue(any(u.endswith("/2/media/upload") for u, _ in x.calls))
            for _ in range(3): e.poll({"ufo_test": [new], "ufo_other": []}, x=x)            # same link again
            self.assertEqual(len(x.posts()), 1)
            e.poll({"ufo_test": [dict(new, link="https://ex.test/new?utm=1")], "ufo_other": []}, x=x)   # same link with query
            self.assertEqual(len(x.posts()), 1)
            e.poll({"ufo_test": [], "ufo_other": [item("Glowing orb hovers over Lancaster Pennsylvania residents report", "https://o.test/zz")]}, x=x)   # same story, other outlet
            self.assertEqual(len(x.posts()), 1)
            e.poll({"ufo_test": [dict(new, link="https://ex.test/x2", guid="")], "ufo_other": []}, x=x)   # same headline same outlet
            self.assertEqual(len(x.posts()), 1)
        finally: e.close()

    def test_stale_undated_and_offtopic_never_posted(self):
        import wire_relevance as WR
        e = Env()
        try:
            e.poll({"ufo_test": [], "ufo_other": []})
            x = FakeX()
            undated = dict(item("Undated craft hovering over Tulsa Oklahoma tonight", "https://ex.test/u"), pub=None)
            stale = item("Very old craft report over Tulsa Oklahoma", "https://ex.test/s", minutes_ago=600)
            r = e.poll({"ufo_test": [undated, stale], "ufo_other": []}, x=x)
            self.assertEqual(x.calls, [])
            gated = dict(SRC, pure=False, id="ufo_test")
            U.feed_sources = lambda: [gated, SRC2]
            r = e.poll({"ufo_test": [item("City council approves new parking garage", "https://ex.test/p")], "ufo_other": []}, x=x)
            self.assertEqual(x.calls, [])
            r = e.poll({"ufo_test": [item("Navy releases new UAP video from carrier", "https://ex.test/uap")], "ufo_other": []}, x=x)
            self.assertEqual(len(x.posts()), 1)
        finally: e.close()

    def test_stub_titles_skipped(self):
        e = Env()
        try:
            e.poll({"ufo_test": [], "ufo_other": []}); x = FakeX()
            e.poll({"ufo_test": [item("UFO-Mail 436", "https://ex.test/m")], "ufo_other": []}, x=x)
            self.assertEqual(x.calls, [])
        finally: e.close()

    def test_per_poll_per_day_and_gap_caps(self):
        e = Env(UFO_X_MAX_PER_POLL="2")
        try:
            e.poll({"ufo_test": [], "ufo_other": []})
            x = FakeX()
            fresh = [item(f"{a} formation {b} hovers beyond {c} harbor", f"https://ex.test/c{a}") for a, b, c in (("crimson", "amber", "violet"), ("cobalt", "scarlet", "emerald"), ("copper", "silver", "golden"), ("indigo", "magenta", "turquoise"))]
            e.poll({"ufo_test": fresh, "ufo_other": []}, x=x)
            self.assertEqual(len(x.posts()), 2)                       # 2 per poll, the rest wait (not recorded)
            e.poll({"ufo_test": fresh, "ufo_other": []}, x=x)
            self.assertEqual(len(x.posts()), 4)
        finally: e.close()
        e = Env(UFO_X_MIN_GAP_S="600")
        try:
            e.poll({"ufo_test": [], "ufo_other": []})
            x = FakeX()
            two = [item("crimson formation amber hovers beyond violet harbor", "https://ex.test/f"), item("cobalt lanterns scarlet drift across emerald desert", "https://ex.test/g")]
            e.poll({"ufo_test": two, "ufo_other": []}, x=x, now=NOW)
            self.assertEqual(len(x.posts()), 1)                       # min gap between posts
        finally: e.close()
        e = Env(UFO_X_MAX_PER_DAY="1")
        try:
            e.poll({"ufo_test": [], "ufo_other": []})
            x = FakeX(); two = [item("crimson formation amber hovers beyond violet harbor", "https://ex.test/h"), item("cobalt lanterns scarlet drift across emerald desert", "https://ex.test/i")]
            e.poll({"ufo_test": two, "ufo_other": []}, x=x); e.poll({"ufo_test": two, "ufo_other": []}, x=x)
            self.assertEqual(len(x.posts()), 1)
        finally: e.close()

    def test_dry_run_without_creds_logs_and_posts_nothing(self):
        e = Env(); 
        for k in ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET"): e.env[k] = ""
        try:
            e.poll({"ufo_test": [], "ufo_other": []})
            x = FakeX(); r = e.poll({"ufo_test": [item()], "ufo_other": []}, x=x)
            self.assertEqual(x.calls, []); self.assertEqual(len(r["dry"]), 1); self.assertTrue(U.text_ok(r["dry"][0]))
            self.assertEqual(e.state()["card_idx"], 1)
        finally: e.close()

    def test_explicit_dry_run_flag_with_creds(self):
        e = Env(UFO_X_DRY_RUN="1")
        try:
            e.poll({"ufo_test": [], "ufo_other": []}); x = FakeX(); r = e.poll({"ufo_test": [item()], "ufo_other": []}, x=x)
            self.assertEqual(x.calls, []); self.assertEqual(len(r["dry"]), 1)
        finally: e.close()

    def test_disabled(self):
        e = Env(UFO_X_ENABLED="0")
        try:
            x = FakeX(); r = e.poll({"ufo_test": [item()], "ufo_other": []}, x=x)
            self.assertEqual(r["error"], "disabled"); self.assertEqual(x.calls, []); self.assertFalse(os.path.exists(e.env["UFO_X_STATE"]))
        finally: e.close()

    def test_failed_media_retries_and_does_not_advance_card(self):
        e = Env()
        try:
            e.poll({"ufo_test": [], "ufo_other": []})
            bad = FakeX(media=500); f = {"ufo_test": [item()], "ufo_other": []}
            r = e.poll(f, x=bad); self.assertEqual(len(r["failed"]), 1); self.assertEqual(bad.posts(), [])
            self.assertEqual(e.state()["card_idx"], 0)
            ok = FakeX(); r = e.poll(f, x=ok); self.assertEqual(len(ok.posts()), 1); self.assertEqual(e.state()["card_idx"], 1)
        finally: e.close()

    def test_ambiguous_create_never_reposts_and_advances_card(self):
        e = Env()
        try:
            e.poll({"ufo_test": [], "ufo_other": []}); f = {"ufo_test": [item()], "ufo_other": []}
            boom = FakeX(boom=True); e.poll(f, x=boom)
            self.assertEqual(e.state()["events"][-1]["status"], "unknown"); self.assertEqual(e.state()["card_idx"], 1)
            ok = FakeX(); e.poll(f, x=ok); self.assertEqual(ok.posts(), [])
        finally: e.close()

    def test_all_feeds_down_is_clean_error_and_late_feed_is_seeded_not_posted(self):
        e = Env()
        try:
            r = e.poll({"ufo_test": "URLError", "ufo_other": "HTTP 500"}); self.assertIn("no UFO", r["error"]); self.assertFalse(os.path.exists(e.env["UFO_X_STATE"]))
            e.poll({"ufo_test": [item("Seeded craft over Boise Idaho", "https://ex.test/b")], "ufo_other": "HTTP 500"})      # first boot, other feed down
            x = FakeX()
            r = e.poll({"ufo_test": [], "ufo_other": [item("Backlog craft over Leeds England", "https://o.test/b")]}, x=x)      # other feed comes back
            self.assertEqual(x.calls, []); self.assertEqual(r["seeded"], 1)
        finally: e.close()

    def test_never_raises_on_garbage(self):
        e = Env()
        try:
            r = U.poll_once(requests=FakeX(), env=e.env, now=NOW, feeds={"ufo_test": [{"nope": 1}]})
            self.assertTrue(r["error"] is None or isinstance(r["error"], str))
        finally: e.close()


class Feed(unittest.TestCase):
    RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><item><title>Orb &amp; lights over Boise</title><link>https://a.test/1</link>
    <pubDate>Tue, 01 Dec 2026 15:00:00 +0000</pubDate><description>&lt;p&gt;Residents saw&lt;/p&gt;</description><guid>g1</guid></item></channel></rss>"""
    ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Atom sighting</title><link rel="alternate" href="https://a.test/2"/>
    <published>2026-12-01T10:00:00-05:00</published><id>tag:a,2</id></entry></feed>"""

    def test_rss_and_atom(self):
        r = U.parse_feed(self.RSS)[0]
        self.assertEqual((r["title"], r["link"], r["guid"]), ("Orb & lights over Boise", "https://a.test/1", "g1")); self.assertEqual(r["summary"], "Residents saw")
        self.assertEqual(r["pub"], U._when("2026-12-01T15:00:00Z"))
        a = U.parse_feed(self.ATOM)[0]
        self.assertEqual(a["link"], "https://a.test/2"); self.assertEqual(a["pub"], U._when("2026-12-01T15:00:00Z"))
        self.assertEqual(U.parse_feed(b"not xml"), [])

    def test_catalog_has_the_global_ufo_feeds(self):
        srcs = U.feed_sources()
        self.assertGreaterEqual(len(srcs), 20)
        self.assertTrue(any(s["id"] == "ufo_mufon" for s in srcs))

    def test_status_shape_and_start_never_raises(self):
        self.assertIn("polls", U.status())


if __name__ == "__main__":
    unittest.main()
