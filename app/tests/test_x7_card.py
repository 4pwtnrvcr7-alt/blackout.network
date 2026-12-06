#!/usr/bin/env python3
"""t570u: v6 CRITICAL ALERT card + summary_large_image link card for x7 (offline; no network, nothing posts)."""
import io, json, os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PIL import Image, ImageDraw, ImageFilter
import alert_card as AC
import story_image as SI
import x7_poster as P

CFG = getattr(P, "_cfg_real", P.cfg)
FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "x7_alert_tor_rankin_scott_smith.json")
SID = "h-86f254dcdd251d"
IT = {"id": SID, "k": "weather", "r": 7, "fs": "2026-12-04T16:00:56Z", "h": "Tornado Warning for 3 counties in Central Mississippi, USA, MS until 11:00AM CST",
      "loc": "3 counties in Central Mississippi, USA", "lat": 32.248, "lon": -89.718}


def cfg(**kw):
    return CFG(dict({"X7_STATE": "/tmp/none.json", "X7_VISION": "0"}, **kw))


def busy_bg():
    im = Image.effect_noise((W2, H2), 64).convert("RGB").filter(ImageFilter.GaussianBlur(1))
    d = ImageDraw.Draw(im)
    for i in range(0, W2, 90): d.line((i, 0, i + 300, H2), fill=(200, 200, 210), width=3)
    return im.convert("RGBA")


W2, H2 = AC.W * AC.S, AC.H * AC.S
ROWS = [("WHEN", "9:59–11:00 AM CST · active"), ("WHERE", "Rankin · Scott · Smith Co., MS"), ("STORM", "NE 35 mph · radar-indicated")]


class Link(unittest.TestCase):
    def test_story_link_has_the_utms(self):
        c = cfg()
        self.assertEqual(P.story_link(c, SID, "weather", 7), "https://blackout.network/wire/h-86f254dcdd251d?utm_source=x&utm_medium=social"
                         "&utm_campaign=x7_critical&utm_content=h-86f254dcdd251d&utm_term=weather-r7")
        self.assertTrue(c["card"] and c["link_card"])
        self.assertEqual(P.post_link(c, IT), P.story_link(c, SID, "weather", 7))

    def test_links_ok_wants_exactly_the_story_link(self):
        c = cfg(); good = P.story_link(c, SID, "weather", 7)
        self.assertTrue(P.links_ok("x " + good, c, SID))
        self.assertFalse(P.links_ok("x " + P.map_link(c, SID), c, SID))
        self.assertFalse(P.links_ok("x " + good.replace(SID, "h-other", 1), c, SID))
        self.assertFalse(P.links_ok("x " + good + " https://evil.example/", c, SID))
        self.assertFalse(P.links_ok("x " + good.replace("x7_critical", "other"), c, SID))

    def test_post_ends_with_the_link_and_passes_text_rules(self):
        with open(FIX) as f: pk = P.nws_pack(json.load(f))
        c = cfg(); link = P.post_link(c, IT)
        with mock.patch.object(P, "spc_why", lambda opener=None: ("", "")), mock.patch.dict(os.environ, {"XAI_API_KEY": ""}):
            text, ws, tags, city, _ = P.compose_nws(IT, pk, c, P.new_state(), link)
        self.assertTrue(text.endswith("\n" + link), text)
        self.assertNotIn("Live map", text)
        self.assertIn("#RankinCounty #ScottCounty #SmithCounty #Mississippi #USA", text)
        self.assertLessEqual(P.x_len(text), 280)
        ok, why = P.text_ok(text, c, SID, pk["desc"] + " " + pk["headline"] + " " + IT["h"]); self.assertTrue(ok, why)


class Card(unittest.TestCase):
    def test_layout_renders_and_passes_the_image_gate(self):
        img, info = AC.compose(busy_bg(), "TORNADO WARNING", ROWS)
        self.assertEqual(img.size, (1200, 630)); self.assertGreaterEqual(info["stat_min_px"], 28)
        ok, why, m = SI.gate(AC.jpeg(img), {"kind": "alert_card"}); self.assertTrue(ok, why)

    def test_needs_three_real_stats_and_a_short_headline(self):
        with self.assertRaises(AC.CardError): AC.compose(busy_bg(), "TORNADO WARNING", ROWS[:2])
        with self.assertRaises(AC.CardError): AC.compose(busy_bg(), "TORNADO WARNING", ROWS[:2] + [("STORM", " ")])
        with self.assertRaises(AC.CardError): AC.compose(busy_bg(), "A VERY LONG HEADLINE HERE", ROWS)

    def test_nws_stats_come_from_the_alert(self):
        with open(FIX) as f: pk = P.nws_pack(json.load(f))
        self.assertEqual(AC.nws_rows(pk), ROWS)

    def test_wire_stats_never_guess(self):
        it = {"h": "Russian missile strike on Kyiv kills 6, injures 21", "loc": "Kyiv, Ukraine", "k": "conflict"}
        rows = AC.wire_rows(it, 1796400000)
        self.assertEqual([r[0] for r in rows], ["WHEN", "WHERE", "TOLL"])
        self.assertEqual("".join(t for t, _ in rows[2][1]), "6 killed · 21 injured")
        self.assertEqual(len(AC.wire_rows({"h": "Clashes in the capital", "loc": "Beirut, Lebanon", "k": "unrest"}, 1796400000)), 2)
        self.assertEqual(AC.wire_head(it), "MISSILE STRIKE")
        self.assertEqual(AC.wire_head({"h": "M6.4 earthquake strikes off Japan", "k": "quake"}), "M6.4 EARTHQUAKE")

    def test_brand_is_lowercase_and_no_b_logo(self):
        src = open(AC.__file__).read()
        self.assertIn('text = "blackout.network"', src); self.assertNotIn("share-logo", src)

    def test_vision_qa_needs_seven_of_ten(self):
        self.assertEqual(AC.vision_ok({"score": 8, "legible": True})[0], True)
        self.assertEqual(AC.vision_ok({"score": 6.5, "legible": True})[0], False)
        self.assertEqual(AC.vision_ok({"score": 9, "lowercase_b_logo": True})[0], False)
        self.assertEqual(AC.vision_ok(None)[0], False)


class Stage(unittest.TestCase):
    def run_stage(self, card=None, err=None, verdict=None, vetoes=()):
        out = {"ws": {"where": "x", "when": "y"}, "reasons": []}
        c = cfg(X7_VISION="1")
        with open(FIX) as f: pk = P.nws_pack(json.load(f))
        side = (lambda *a, **k: (_ for _ in ()).throw(AC.CardError(err))) if err else (lambda *a, **k: card)
        with mock.patch.object(AC, "card_nws", side_effect=side), mock.patch.object(P, "vision_card", return_value=verdict):
            P._card_stage(out, IT, pk, None, None, {}, 92.0, list(vetoes), c, P.new_state(), 1796400000.0)
        return out

    def good(self):
        img, _ = AC.compose(busy_bg(), "TORNADO WARNING", ROWS)
        return AC.jpeg(img), {"kind": "alert_card", "stats": ROWS}

    def test_good_card_posts(self):
        o = self.run_stage(card=self.good(), verdict={"score": 8.5, "legible": True})
        self.assertTrue(o["card"]); self.assertEqual(o["decision"], "post"); self.assertGreaterEqual(o["confidence"], 80.0); self.assertEqual(o["verified"], "map card")   # t622u: our own passed card is scored on the facts, not capped by vision disagreement

    def test_render_error_falls_back_to_the_catalog_card(self):
        o = self.run_stage(err="satellite unavailable")
        self.assertIsNone(o["image"]); self.assertEqual(o["image_meta"]["kind"], "catalog_fallback"); self.assertIn("satellite", o["card_fallback"])

    def test_low_score_falls_back(self):
        o = self.run_stage(card=self.good(), verdict={"score": 6, "legible": True})
        self.assertIsNone(o["image"]); self.assertIn("card score", o["card_fallback"])

    def test_text_veto_still_blocks(self):
        o = self.run_stage(card=self.good(), verdict={"score": 9}, vetoes=["text: links"])
        self.assertEqual(o["confidence"], 0.0); self.assertNotEqual(o["decision"], "post")


class _R:
    def __init__(self, body, ct="text/html", status=200): self.b, self.status, self.headers = body, status, {"Content-Type": ct}
    def read(self, n=-1): return self.b
    def __enter__(self): return self
    def __exit__(self, *a): return False


def opener_for(page, img_bytes, img_ct="image/jpeg"):
    seen = []
    def op(req, timeout=None):
        seen.append(req.get_header("User-agent"))
        return _R(page.encode()) if "/wire/" in req.full_url else _R(img_bytes, img_ct)
    op.seen = seen
    return op


class CardReady(unittest.TestCase):
    def setUp(self):
        img, _ = AC.compose(busy_bg(), "TORNADO WARNING", ROWS); self.jpg = AC.jpeg(img)
        import hashlib; self.sha = hashlib.sha256(self.jpg).hexdigest()
        self.c = cfg(); self.link = P.story_link(self.c, SID, "weather", 7)

    def page(self, img, card="summary_large_image"):
        return f'<meta name="twitter:card" content="{card}"><meta name="twitter:image" content="{img}">'

    def test_registered_card_ok_as_twitterbot(self):
        op = opener_for(self.page(f"https://blackout.network/og/story/{SID}.jpg?v={self.sha[:10]}"), self.jpg)
        self.assertEqual(P.card_ready(self.c, self.link, self.sha, op), "")
        self.assertTrue(all(u.startswith("Twitterbot") for u in op.seen))

    def test_logo_or_small_or_wrong_card_type_refused(self):
        self.assertIn("logo", P.card_ready(self.c, self.link, None, opener_for(self.page("/static/img/share-logo-1200.png"), self.jpg)))
        self.assertIn("summary_large_image", P.card_ready(self.c, self.link, None, opener_for(self.page("/og/x.jpg", "summary"), self.jpg)))
        b = io.BytesIO(); Image.new("RGB", (600, 315), (9, 9, 9)).save(b, "JPEG")
        self.assertIn("not a large card", P.card_ready(self.c, self.link, None, opener_for(self.page("/og/topic/a.jpg"), b.getvalue())))
        self.assertIn("not the registered", P.card_ready(self.c, self.link, self.sha, opener_for(self.page("/og/topic/a.jpg"), self.jpg)))


class Publish(unittest.TestCase):
    def test_link_card_posts_without_media(self):
        import eq_x_poster as X
        with mock.patch.object(X, "creds", return_value=("oauth1", {})), mock.patch.object(X, "upload_image") as up, \
                mock.patch.object(X, "create_post", return_value="123") as cp:
            self.assertEqual(P.publish(cfg(), "T https://blackout.network/wire/x", None, requests=object()), "123")
        up.assert_not_called(); self.assertIsNone(cp.call_args[0][4])

    def test_catalog_fallback_skips_registration_but_checks_the_card(self):
        c = cfg(); st = P.new_state()
        b = {"id": SID, "rank": 7, "fs": 1796400000.0, "text": "T\n" + P.story_link(c, SID, "weather", 7), "image": None,
             "image_meta": {"kind": "catalog_fallback"}, "confidence": 85.0}
        with mock.patch.object(P, "ensure_story_image") as es, mock.patch.object(P, "card_ready", return_value="share image is the logo") as cr, \
                mock.patch.object(P, "publish") as pub, mock.patch.object(P, "save_state"), mock.patch.object(P, "log_event"):
            self.assertIsNone(P._publish_record(c, st, b, 1796400060.0))
        es.assert_not_called(); cr.assert_called_once(); pub.assert_not_called()
        self.assertIsNone(cr.call_args[0][2])


if __name__ == "__main__":
    unittest.main()
