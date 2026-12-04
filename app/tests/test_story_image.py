"""story_image (t519u + t520u): the strict image quality gate, and the one store the X post, the /wire/<id> hero and the share card read. Offline, Pillow only."""
import base64, hashlib, io, json, os, random, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PIL import Image, ImageDraw, ImageFilter
import story_image as SI
import x7_poster as P

# t570u: these suites pin the pre-v6 behaviour (media upload + Heat Map link). The v6 card + link-card path is tested in test_x7_card.py.
if not hasattr(P, "_cfg_real"):
    P._cfg_real = P.cfg
    def _legacy_cfg(env=None, _r=P._cfg_real):
        e = dict(os.environ if env is None else env); e.setdefault("X7_CARD_V6", "0"); e.setdefault("X7_LINK_CARD", "0")
        return _r(e)
    P.cfg = _legacy_cfg
import x7_node as N

CID = "h-3cf7d66f2cf11e"


def sharp(w=1200, h=675, seed=1):
    """A busy, crisp image (radar-like blobs and fine lines) that passes every threshold."""
    rnd = random.Random(seed)
    im = Image.new("RGB", (w, h), (10, 14, 28)); d = ImageDraw.Draw(im)
    for _ in range(900):
        x, y = rnd.randrange(w), rnd.randrange(h); r = rnd.randrange(2, 14)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)), outline=(255, 255, 255))
    for _ in range(300):
        d.line([rnd.randrange(w), rnd.randrange(h), rnd.randrange(w), rnd.randrange(h)], fill=(240, 240, 255), width=1)
    return im


def enc(im, q=92):
    b = io.BytesIO(); im.save(b, "JPEG", quality=q, subsampling=0); return b.getvalue()


GOOD = enc(sharp())


class Gate(unittest.TestCase):
    def test_good_image_passes(self):
        ok, why, m = SI.gate(GOOD, {})
        self.assertTrue(ok, why); self.assertEqual((m["w"], m["h"]), (1200, 675))

    def reasons(self, jpg, meta=None, vision=None):
        ok, why, _ = SI.gate(jpg, meta or {}, vision); self.assertFalse(ok); return " | ".join(why)

    def test_size_aspect_and_format(self):
        self.assertIn("too small", self.reasons(enc(sharp(960, 540))))
        self.assertIn("aspect", self.reasons(enc(sharp(1200, 1200))))
        self.assertIn("aspect", self.reasons(enc(sharp(1400, 560))))
        self.assertIn("not a JPEG", self.reasons(b"\x89PNG" + b"0" * 9000))
        self.assertTrue(SI.gate(enc(sharp(1200, 630)), {})[0])                 # 1.91:1 share-card shape is fine

    def test_blur_and_upscale_are_rejected(self):
        self.assertIn("blurry", self.reasons(enc(sharp().filter(ImageFilter.GaussianBlur(2)))))
        up = sharp(600, 338).resize((1200, 675), Image.BICUBIC)
        self.reasons(enc(up))                                                           # rejected (soft detail ratio and/or blocking, whichever trips first)
        self.assertIn("would be upscaled", self.reasons(GOOD, {"source_w": 800}))
        self.assertIn("upscaled", self.reasons(GOOD, {"upscaled": True}))

    def test_jpeg_artifacts_are_rejected(self):
        self.assertIn("heavy JPEG compression", self.reasons(enc(sharp(), 30)))
        self.assertIn("heavy JPEG compression", self.reasons(enc(sharp(), 15)))
        self.assertIn("blocking", self.reasons(enc(sharp().resize((600, 338)).resize((1200, 675), Image.NEAREST), 92)))

    def test_letterbox_and_placeholder(self):
        lb = Image.new("RGB", (1200, 675), (0, 0, 0)); lb.paste(sharp(1200, 560), (0, 57))
        self.assertIn("letterbox", self.reasons(enc(lb)))
        self.assertIn("flat or placeholder", self.reasons(enc(Image.new("RGB", (1200, 675), (30, 30, 40)))))

    def test_dark_ocean_edge_is_not_a_letterbox(self):
        bg = Image.new("RGB", (1200, 675), (10, 14, 28))
        row = Image.new("L", (1200, 1)); row.putdata([255 if x < 900 else max(0, 255 - (x - 900) * 255 // 150) for x in range(1200)])   # content fades into a smooth dark edge
        im = Image.composite(sharp(), bg, row.resize((1200, 675)))
        self.assertEqual(SI.gate(enc(im), {})[2]["bars"]["right"], 0.0)

    def test_lowercase_b_logo_is_banned(self):
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "brand", "share-logo-1200.b64")
        logo = Image.open(io.BytesIO(base64.b64decode(open(p, "rb").read()))).convert("RGB").resize((1200, 675))
        self.assertIn("banned", self.reasons(enc(logo)))

    def test_vision_flags(self):
        v = {"looks_wonderful": 90}
        self.assertTrue(SI.gate(GOOD, {}, v)[0])
        for k in ("watermark_or_logo", "stray_text", "credit_text", "burned_caption", "letterbox_or_stretched", "blurry", "artifacts", "placeholder"):
            self.assertIn("vision", self.reasons(GOOD, {}, dict(v, **{k: True})))
        self.assertIn("looks 60/100", self.reasons(GOOD, {}, {"looks_wonderful": 60}))
        self.assertIn("no look score", self.reasons(GOOD, {}, {}))

    def test_third_party_photo_needs_vision(self):
        self.assertIn("needs the vision check", self.reasons(GOOD, {"third_party": True}))
        self.assertTrue(SI.gate(GOOD, {"third_party": True}, {"looks_wonderful": 88})[0])


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.p = mock.patch.object(SI, "DIRS", (self.tmp.name,)); self.p.start(); SI._MEM.clear()
        self.cr = [{"what": "NOAA NEXRAD composite reflectivity (via Iowa Environmental Mesonet)", "license": "Public domain (U.S. Government work)", "url": "https://mesonet.agron.iastate.edu/"},
                   {"what": "NASA VIIRS Black Marble (via NASA GIBS)", "license": "Public domain (U.S. Government work)", "url": "https://gibs.earthdata.nasa.gov/"}]

    def tearDown(self):
        self.p.stop(); self.tmp.cleanup(); SI._MEM.clear()

    def test_register_refuses_a_failing_image_and_a_bad_sha(self):
        code, out = SI.register(CID, enc(sharp().filter(ImageFilter.GaussianBlur(2))), self.cr)
        self.assertEqual(code, 422); self.assertIsNone(SI.get(CID))
        self.assertEqual(SI.register(CID, GOOD, self.cr, sha="0" * 64)[0], 400)
        self.assertEqual(SI.register("../etc", GOOD, self.cr)[0], 400)

    def test_one_source_of_truth_page_card_and_bytes(self):
        code, out = SI.register(CID, GOOD, self.cr, alt="Tornado Warning", kind="radar_alert")
        self.assertEqual(code, 200); sha = hashlib.sha256(GOOD).hexdigest(); self.assertEqual(out["sha"], sha)
        self.assertEqual(SI.og_url(CID), f"https://blackout.network/og/story/{CID}.jpg?v={sha[:10]}")
        h = SI.hero(CID); self.assertEqual(h["src"], f"/og/story/{CID}.jpg?v={sha[:10]}"); self.assertEqual((h["w"], h["h"]), (1200, 675))
        self.assertTrue(h["credit_line"].startswith("Image: NOAA NEXRAD composite reflectivity, NASA VIIRS Black Marble. Public domain"))
        self.assertNotIn("via", h["credit_line"])
        import topic_og, og
        self.assertEqual(topic_og.story_image_url(CID, category="weather", title="Tornado Warning"), SI.og_url(CID))        # share card
        tags = og.tags(title="t", desc="d", url="https://blackout.network/wire/" + CID, story_id=CID, category="weather")
        self.assertIn(f'<meta property="og:image" content="{SI.og_url(CID)}">', tags); self.assertIn(f'<meta name="twitter:image" content="{SI.og_url(CID)}">', tags)
        self.assertIn('og:image:width" content="1200"', tags); self.assertIn('og:image:height" content="675"', tags)
        code, body, ctype, hdr = SI.handle_get(f"/og/story/{CID}.jpg")                                                          # the exact bytes the X post uploaded
        self.assertEqual((code, ctype), (200, "image/jpeg")); self.assertEqual(hashlib.sha256(body).hexdigest(), sha)
        self.assertEqual(SI.handle_get("/og/story/zzzz.jpg")[0], 404)

    def test_other_stories_keep_the_topic_card(self):
        import topic_og
        self.assertIn("/og/topic/", topic_og.story_image_url("a" * 16, category="weather", title="Storm"))

    def test_kill_switch(self):
        SI.register(CID, GOOD, self.cr); SI._MEM.clear()
        with mock.patch.dict(os.environ, {"BN_STORY_IMAGE_LIVE": "0"}):
            self.assertIsNone(SI.get(CID)); self.assertIsNone(SI.og_url(CID))

    def test_node_endpoint(self):
        pl = {"id": CID, "sha": hashlib.sha256(GOOD).hexdigest(), "jpg_b64": base64.b64encode(GOOD).decode(), "credits": self.cr, "alt": "x", "image_kind": "radar_alert"}
        with mock.patch.object(N, "append_log"):
            self.assertEqual(N.handle_image(dict(pl, jpg_b64="!!"))[0], 400)
            code, out = N.handle_image(pl)
        self.assertEqual(code, 200); self.assertEqual(out["sha"], pl["sha"])

    def test_credit_never_enters_the_pixels_or_the_post(self):
        # the registered bytes are exactly what was sent (no re-encode, no overlay); the credit lives only in the sidecar record
        SI.register(CID, GOOD, self.cr)
        with open(SI.jpeg_path(CID), "rb") as f: self.assertEqual(f.read(), GOOD)
        self.assertNotIn("NOAA", P.generic_text.__doc__ or "")


class PostFlow(unittest.TestCase):
    """x7_poster._publish_record with the image gate ON: nothing posts unless the image passes AND the live page serves the same bytes."""
    def setUp(self):
        self.c = P.cfg({"X7_STATE": "/tmp/none.json"}); self.st = P.new_state()
        self.link = P.map_link(self.c, CID)
        self.b = {"id": CID, "rank": 7, "fs": 1796339940.0 - 60, "text": "T " + self.link, "image": GOOD, "image_meta": {"sources": []}, "headline": "Tornado Warning", "approved": False}
        self.now = 1796339940.0

    def run_flow(self, b, node=None, page=(True, "")):
        with mock.patch.object(P, "publish", return_value="77") as pub, mock.patch.object(P, "log_event"), mock.patch.object(P, "save_state"), \
                mock.patch.object(P, "node_post_raw", return_value=node or (200, {"sha": hashlib.sha256(b["image"] or b"").hexdigest()})) as nr, \
                mock.patch.object(P, "page_serves_image", return_value=page) as pg, mock.patch.object(P.time, "sleep"), mock.patch.dict(os.environ, {"X7_IMAGE_GATE": "1"}), \
                mock.patch("eq_x_poster.Ambiguous", Exception, create=True):
            r = P._publish_record(self.c, self.st, b, self.now); return r, pub, nr, pg

    def test_good_image_registered_verified_then_posted_with_the_same_bytes(self):
        r, pub, nr, pg = self.run_flow(self.b)
        self.assertEqual(r, "77"); nr.assert_called_once(); pg.assert_called_once()
        self.assertEqual(pub.call_args[0][2], GOOD)                                  # X gets exactly the registered bytes
        self.assertEqual(nr.call_args[0][2]["sha"], hashlib.sha256(GOOD).hexdigest())

    def test_failing_image_never_posts_and_is_never_registered(self):
        r, pub, nr, pg = self.run_flow(dict(self.b, image=enc(sharp().filter(ImageFilter.GaussianBlur(2)))))
        self.assertIsNone(r); pub.assert_not_called(); nr.assert_not_called(); self.assertEqual(self.st["posts"][-1]["status"], "blocked")

    def test_web_node_refusal_or_page_mismatch_blocks_the_post(self):
        r, pub, nr, pg = self.run_flow(self.b, node=(422, {"error": "image gate", "reasons": ["blurry"]}))
        self.assertIsNone(r); pub.assert_not_called()
        r, pub, nr, pg = self.run_flow(self.b, page=(False, "page hero is not the registered image"))
        self.assertIsNone(r); pub.assert_not_called()

    def test_gate_off_is_the_old_behaviour(self):
        with mock.patch.object(P, "publish", return_value="9") as pub, mock.patch.object(P, "log_event"), mock.patch.object(P, "save_state"), \
                mock.patch.object(P, "node_post_raw") as nr, mock.patch.dict(os.environ, {"X7_IMAGE_GATE": "0"}):
            self.assertEqual(P._publish_record(self.c, self.st, dict(self.b, image=b"\xff\xd8\xff" + b"0" * 6000), self.now), "9"); nr.assert_not_called()

    def test_build_skips_a_failing_image_instead_of_holding(self):
        import x7_image as XI
        bad = enc(sharp().filter(ImageFilter.GaussianBlur(2)))
        it = {"id": CID, "t": "2026-12-03T23:17:24Z", "fs": "2026-12-03T23:17:24Z", "h": "Tornado Warning for Harris, TX", "k": "weather", "r": 7, "loc": "Harris, TX, USA",
              "lat": 30.0, "lon": -95.5, "a": 0, "l": []}
        with mock.patch.object(XI, "compose_mapcard", return_value=(bad, {"kind": "map_card", "sources": []})), \
                mock.patch.object(P, "generic_text", return_value=("TORNADO. Live map: " + self.link, "t", {"what": "a", "when": "b", "where": "c"})), \
                mock.patch.object(P, "text_ok", return_value=(True, [])), mock.patch.object(P, "vision_check", return_value=(95.0, [], {"looks_wonderful": 95})):
            b = P.build(it, P.cfg({"X7_STATE": "/tmp/none.json"}), P.new_state(), None, 1796339940.0)
        self.assertEqual(b["decision"], "skip"); self.assertTrue(any(r.startswith("image gate:") for r in b["reasons"]))


if __name__ == "__main__":
    unittest.main()
