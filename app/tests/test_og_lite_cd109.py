"""CD-109 (Dec 5 2026): lightweight per-story /wire share card (og_lite) + the ledger rules (t615u). Offline."""
import hashlib, io, itertools, os, sys, tempfile, time, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import image_ledger as IL
import og_lite as L

F = {"title": "Tornado Warning for Harris, TX, USA until 5:45PM CST", "rank": 7, "cat": "weather", "loc": "Harris, TX, USA",
     "when": "Dec 5, 4:44 PM ET", "lat": None, "lon": None}


class Card(unittest.TestCase):
    def test_size_format_and_cost(self):
        t = time.time(); b = L.render("h-aaaaaaaaaaaaaa", f=F); dt = time.time() - t
        from PIL import Image
        im = Image.open(io.BytesIO(b)); self.assertEqual(im.size, (1200, 630)); self.assertEqual(im.format, "JPEG")
        self.assertLess(len(b), 300_000); self.assertLess(dt, 1.5)

    def test_text_stays_inside_the_1x1_crop_and_no_white_outside(self):
        from PIL import Image
        im = Image.open(io.BytesIO(L.render("h-bbbbbbbbbbbbbb", f=dict(F, lat=33.6, lon=-99.2)))).convert("RGB")
        bright = 0
        for x in list(range(0, 290)) + list(range(910, 1200)):
            for y in range(100, 600, 3):
                r, g, b = im.getpixel((x, y))
                if min(r, g, b) >= 250: bright += 1
        self.assertEqual(bright, 0)

    def test_pill_is_red_only_for_rank_7_and_never_yellow(self):
        from PIL import Image
        hi = Image.open(io.BytesIO(L.render("h-cccccccccccccc", f=dict(F, rank=7)))).convert("RGB").getpixel((560, 40))
        lo = Image.open(io.BytesIO(L.render("h-cccccccccccccc", f=dict(F, rank=3)))).convert("RGB").getpixel((560, 40))
        self.assertGreater(hi[0], 200); self.assertLess(hi[1], 80)
        self.assertFalse(lo[0] > 200 and lo[1] < 80)
        for p in L.PAL.values():
            for c in p: self.assertFalse(c[0] > 200 and c[1] > 200 and c[2] < 120, c)

    def test_whole_headline_is_kept_and_font_steps_down(self):
        long = ("Fire breaks out in Chinese traffic tunnel, killing 22 people in Fujian province as rescuers search overnight for trapped drivers").upper()
        px, lines = L.fit_headline(long)
        self.assertEqual(" ".join(lines), long); self.assertLessEqual(len(lines), 4)
        px2, lines2 = L.fit_headline("TORNADO WARNING"); self.assertGreater(px2, px)
        self.assertNotIn("…", "".join(lines))
        L.render("h-dddddddddddddd", f=dict(F, title=long))

    def test_rows_are_real_only(self):
        a = L.render("h-eeeeeeeeeeeeee", f=dict(F, loc="", when="")); self.assertTrue(a)

    def test_same_words_different_stories_are_different_pictures(self):
        pal = L._pal("weather", 7); H = []
        for i in range(14):
            im = L._background(f"h-{i:014x}", 0, F, pal).convert("RGB"); H.append((IL.dhash(im), IL.phash(im)))
        for a, b in itertools.combinations(H, 2): self.assertFalse(IL.near(*a, *b))
        self.assertNotEqual(L.render("h-1111111111111a", f=F), L.render("h-1111111111111b", f=F))
        self.assertEqual(L.render("h-1111111111111a", f=F), L.render("h-1111111111111a", f=F))     # stable per story

    def test_id_rules_and_route(self):
        self.assertIsNone(L.get("../etc/passwd")); self.assertEqual(L.handle_get("/og/card/nope.jpg")[0], 404)
        self.assertEqual(L.handle_get("/og/card/h-zz.jpg")[0], 404)
        self.assertIn("/og/card/h-abc123.jpg?v=lite1-", L.url("h-abc123", "T"))
        self.assertEqual(L.url("h-abc123", "T"), L.url("h-abc123", "T"))


class Served(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); IL._DB.clear(); L._MEM.clear()
        self.e = mock.patch.dict(os.environ, {"BN_IMAGE_LEDGER": os.path.join(self.tmp.name, "l.db")}); self.e.start()
        self.d = mock.patch.object(L, "_dir", return_value=self.tmp.name); self.d.start()
        self.f = mock.patch.object(L, "facts", return_value=dict(F)); self.f.start()

    def tearDown(self):
        self.f.stop(); self.d.stop(); self.e.stop(); IL._DB.clear(); L._MEM.clear(); self.tmp.cleanup()

    def test_served_card_is_registered_in_the_ledger_and_cached(self):
        cid = "h-2222222222222a"
        code, b, ct, hd = L.handle_get(f"/og/card/{cid}.jpg")
        self.assertEqual((code, ct), (200, "image/jpeg"))
        row = IL.find_dup("", "", None, None, "other")      # nothing near
        self.assertIsNone(row); self.assertEqual(IL.count(), 1); self.assertEqual(IL.owner(L.url_path(cid)), cid)
        L._MEM.clear()
        self.assertEqual(L.get(cid), b)                      # from the disk copy
        self.assertEqual(IL.count(), 1)

    def test_claim_made_before_render_gets_its_hashes(self):
        cid = "h-3333333333333a"
        self.assertTrue(IL.claim_url(L.url(cid, "T"), cid))
        L.get(cid)
        con = IL._db(); r = con.execute("SELECT dh, ph, src FROM img WHERE url=?", (L.url_path(cid),)).fetchone()
        self.assertIsNotNone(r[0]); self.assertEqual(r[2], "wire_lite"); self.assertEqual(IL.count(), 1)

    def test_a_ledger_repeat_is_never_served(self):
        calls = []
        def dup(url, sha, dh, ph, story):
            calls.append(1); return {"why": "near-duplicate", "story": "h-other"} if len(calls) < 4 else None
        with mock.patch.object(IL, "find_dup", dup):
            self.assertIsNotNone(L.get("h-4444444444444a"))
        self.assertEqual(len(calls), 4)                      # three repeats rejected, the fourth seed served
        L._MEM.clear()
        with mock.patch.object(IL, "find_dup", lambda *a, **k: {"why": "url", "story": "h-other"}):
            self.assertIsNone(L.get("h-5555555555555a"))
            self.assertEqual(L.handle_get("/og/card/h-5555555555555a.jpg")[0], 404)

    def test_no_headline_no_card_and_no_facts_not_cached(self):
        with mock.patch.object(L, "facts", return_value=dict(F, title="")):
            self.assertIsNone(L.get("h-6666666666666a"))
        L._MEM.clear()
        with mock.patch.object(L, "facts", return_value=dict(F, when="", loc="")):
            self.assertIsNotNone(L.get("h-7777777777777a"))
            self.assertNotIn("h-7777777777777a", L._MEM)
            self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "h-7777777777777a.jpg")))

    def test_exhausted_catalog_falls_back_to_the_story_card(self):
        import topic_og
        u = "https://blackout.network/og/topic/weather/tornado/03.jpg?v=1"
        alts = [u.replace("03", "01"), u.replace("03", "02"), u]
        got = [topic_og._unique_share(f"h-{i}000000000000a", u, alts, "Tornado Warning") for i in range(5)]
        self.assertEqual(len(set(got)), 5)                    # five stories, five different images
        self.assertEqual(sum("/og/card/" in g for g in got), 2)
        self.assertEqual(topic_og._unique_share("h-3000000000000a", u, alts, "Tornado Warning"), got[3])   # stable per story


if __name__ == "__main__":
    unittest.main()
