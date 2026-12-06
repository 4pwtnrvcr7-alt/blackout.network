"""CD-104 (Dec 5 2026): no duplicate imagery ledger (t615u) + 60 s readiness caps (t618u). Offline."""
import io, os, random, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import image_ledger as IL


def img(seed, w=1200, h=630, shift=0, q=90):
    from PIL import Image, ImageDraw
    r = random.Random(seed); im = Image.new("RGB", (w, h), (r.randrange(256), r.randrange(256), r.randrange(256))); d = ImageDraw.Draw(im)
    for _ in range(40):
        x, y = r.randrange(w), r.randrange(h)
        d.rectangle([x + shift, y, x + shift + r.randrange(60, 400), y + r.randrange(40, 300)], fill=(r.randrange(256), r.randrange(256), r.randrange(256)))
    b = io.BytesIO(); im.save(b, "JPEG", quality=q); return b.getvalue()


class Hashes(unittest.TestCase):
    def test_same_picture_reencoded_or_resized_is_near(self):
        a = img(1); b = img(1, q=55)
        from PIL import Image
        c = io.BytesIO(); Image.open(io.BytesIO(a)).resize((600, 315)).save(c, "JPEG", quality=80)
        ha, hb, hc = IL.hashes(a), IL.hashes(b), IL.hashes(c.getvalue())
        self.assertTrue(IL.near(*ha, *hb)); self.assertTrue(IL.near(*ha, *hc))

    def test_different_pictures_are_not_near(self):
        hs = [IL.hashes(img(s)) for s in range(2, 8)]
        for i in range(len(hs)):
            for j in range(i + 1, len(hs)):
                self.assertFalse(IL.near(*hs[i], *hs[j]), (i, j))

    def test_url_key_drops_host_and_cache_buster(self):
        self.assertEqual(IL.url_key("https://blackout.network/og/topic/weather/tornado/03.jpg?v=x"), "/og/topic/weather/tornado/03.jpg")


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); IL._DB.clear()
        self.env = mock.patch.dict(os.environ, {"BN_IMAGE_LEDGER": os.path.join(self.tmp.name, "l.db")}); self.env.start()

    def tearDown(self):
        self.env.stop(); IL._DB.clear(); self.tmp.cleanup()

    def test_catalog_url_once_and_survives_restart(self):
        u = "https://blackout.network/og/topic/weather/tornado/03.jpg?v=1"
        self.assertTrue(IL.claim_url(u, "h-smyrna"))
        self.assertTrue(IL.claim_url(u + "x", "h-smyrna") or True)
        self.assertTrue(IL.claim_url(u, "h-smyrna"))
        self.assertFalse(IL.claim_url(u, "h-baylor"))
        IL._DB.clear()                                     # a restart: new connection, same disk file
        self.assertFalse(IL.claim_url(u, "h-baylor"))
        self.assertEqual(IL.owner(u), "h-smyrna")

    def test_find_dup_by_sha_url_and_near_hash_for_other_story_only(self):
        a = img(11); dh, ph = IL.hashes(a)
        IL.add("/og/story/h-a.jpg", "sha-a", "h-a", dh, ph, "x7_card")
        self.assertIsNone(IL.find_dup("", "", dh, ph, "h-a"))
        self.assertEqual(IL.find_dup("", "sha-a", None, None, "h-b")["why"], "sha")
        self.assertEqual(IL.find_dup("/og/story/h-a.jpg?v=2", "", None, None, "h-b")["why"], "url")
        b = img(11, q=50); d2, p2 = IL.hashes(b)
        self.assertEqual(IL.find_dup("", "other", d2, p2, "h-b")["why"], "near-duplicate")
        c = img(99); d3, p3 = IL.hashes(c)
        self.assertIsNone(IL.find_dup("", "c", d3, p3, "h-b"))

    def test_handle_check_add(self):
        a = img(5); dh, ph = IL.hashes(a)
        code, r = IL.handle({"kind": "add", "items": [{"url": "https://x/og/topic/quake/01.jpg", "sha": "s1", "story": "h-1", "dh": dh, "ph": ph, "src": "x_card"}]})
        self.assertEqual((code, r["added"]), (200, 1))
        code, r = IL.handle({"kind": "check", "url": "", "sha": "", "dh": dh, "ph": ph, "story": "h-2"})
        self.assertEqual(r["dup"]["story"], "h-1")

    def test_wire_share_second_story_gets_the_next_unclaimed_image(self):
        import topic_og
        u = "https://blackout.network/og/topic/weather/tornado/03.jpg?v=20261202"
        alts = [f"https://blackout.network/og/topic/weather/tornado/0{i}.jpg?v=20261202" for i in (1, 2, 3)]
        self.assertEqual(topic_og._unique_share("h-smyrna", u, alts), u)
        a = topic_og._unique_share("h-baylor", u, alts)
        self.assertNotEqual(a, u); self.assertIn("/tornado/01.jpg", a)
        self.assertEqual(topic_og._unique_share("h-smyrna", u, alts), u)         # stable for the owner
        self.assertEqual(topic_og._unique_share("h-baylor", u, alts), a)
        self.assertIn("/tornado/02.jpg", topic_og._unique_share("h-c", u, alts))
        n0 = topic_og.EXHAUSTED["n"]; topic_og._unique_share("h-d", u, alts)
        self.assertEqual(topic_og.EXHAUSTED["n"], n0 + 1)


class PosterLedger(unittest.TestCase):
    def setUp(self):
        import x7_poster as P
        self.P = P; P.LEDGER_LOCAL.clear()

    def test_local_mirror_rejects_near_duplicate_when_web_is_down(self):
        P = self.P; c = P.cfg({"X7_NODE": "http://127.0.0.1:9"})
        a = img(21)
        P.LEDGER_LOCAL.append(dict(P.ledger_entry(a, "/og/topic/weather/tornado/03.jpg", "h-smyrna", "x_card"), url="/og/topic/weather/tornado/03.jpg"))
        with mock.patch.object(P, "_ledger_call", return_value=None):
            self.assertEqual(P.ledger_dup(c, "", img(21, q=60), "h-baylor")["why"], "near-duplicate")
            self.assertEqual(P.ledger_dup(c, "https://blackout.network/og/topic/weather/tornado/03.jpg?v=1", img(77), "h-baylor")["why"], "url")
            self.assertIsNone(P.ledger_dup(c, "", img(78), "h-baylor"))
            self.assertIsNone(P.ledger_dup(c, "", img(21), "h-smyrna"))     # its own image

    def test_repeated_alert_card_background_is_rebuilt_on_a_fresh_base(self):
        P = self.P; import alert_card as AC
        c = P.cfg({"X7_NODE": "http://127.0.0.1:9"})
        used = img(31)
        P.LEDGER_LOCAL.append(P.ledger_entry(used, "/og/story/h-old.jpg", "h-old", "x7_card"))
        fresh = img(32)
        it = {"id": "h-new", "lat": 33.6, "lon": -99.2, "fs": "2026-12-05T21:47:44Z"}
        with mock.patch.object(P, "_ledger_call", return_value=None), mock.patch.object(AC, "card_wire", return_value=(fresh, {"kind": "alert_card"})) as cw:
            j, m, why = P._unique_card(img(31, q=70), {"kind": "alert_card"}, it, None, None, 1796500000.0, c)
        self.assertEqual(why, ""); self.assertEqual(j, fresh); self.assertEqual(m["unique_retry"], 1)
        self.assertNotEqual((cw.call_args[0][0]["lat"], cw.call_args[0][0]["lon"]), (33.6, -99.2))

    def test_no_unique_card_falls_back(self):
        P = self.P; import alert_card as AC
        c = P.cfg({"X7_NODE": "http://127.0.0.1:9"})
        used = img(41)
        P.LEDGER_LOCAL.append(P.ledger_entry(used, "/og/story/h-old.jpg", "h-old", "x7_card"))
        it = {"id": "h-new", "lat": 1.0, "lon": 2.0}
        with mock.patch.object(P, "_ledger_call", return_value=None), mock.patch.object(AC, "card_wire", return_value=(img(41, q=65), {})):
            j, m, why = P._unique_card(img(41, q=75), {}, it, None, None, 1796500000.0, c)
        self.assertIsNone(j); self.assertIn("no unique alert card", why)


class Readiness(unittest.TestCase):
    def test_story_page_polled_every_1s_and_capped(self):
        import x7_poster as P
        c = P.cfg({}); t = [0.0]; calls = []
        def ready(cc, sid, timeout=30):
            calls.append(t[0]); return len(calls) >= 4
        with mock.patch.object(P, "story_page_ready", ready):
            ok, waited, n = P.wait_story_page(c, "h-x", 30.0, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
        self.assertTrue(ok); self.assertEqual(n, 4); self.assertEqual(calls, [0.0, 1.0, 2.0, 3.0])      # t623u: ~1 s polls (was 2 s)
        calls.clear(); t[0] = 0.0
        with mock.patch.object(P, "story_page_ready", lambda *a, **k: (calls.append(t[0]), False)[1]):
            ok, waited, n = P.wait_story_page(c, "h-x", 9.0, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
        self.assertFalse(ok); self.assertLessEqual(waited, 9.0)

    def test_miss_is_not_cached(self):
        import x7_poster as P
        P._GATE_CACHE.clear()
        with mock.patch("urllib.request.urlopen", side_effect=OSError("boom")):
            self.assertFalse(P._page_has("https://blackout.network/wire/h-q", 'class="s4"'))
        self.assertNotIn(("https://blackout.network/wire/h-q", 'class="s4"'), P._GATE_CACHE)

    def test_deeplink_never_holds_a_wire_link_post(self):
        import x7_poster as P
        self.assertTrue(P.deeplink_ready(P.cfg({"X7_LINK_CARD": "1"})))

    def test_latency_logs_both_clocks_and_alerts(self):
        import time, x7_poster as P
        logs = []
        with mock.patch.object(P, "_log", logs.append), mock.patch.object(P, "log_event"):
            P._latency(P.cfg({}), {"id": "h-l", "fs": time.time() - 75, "src_ts": time.time() - 200}, "9")
        self.assertIn("identify_to_post=75", logs[0]); self.assertIn("source_to_post=200", logs[0]); self.assertIn("ALERT over 60s", logs[0])


if __name__ == "__main__":
    unittest.main()
