#!/usr/bin/env python3
"""R-061 (Matt pt667u, Dec 6 2026): x7 never holds and never emails. Place-driven alerts always post their verified map card; other stories post a VERIFIED
photo, else an exact-pin map card, else a verified catalog card, else skip quietly. Offline: no network, nothing posts."""
import copy, io, json, os, sys, tempfile, time, unittest
from concurrent.futures import Future
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PIL import Image, ImageDraw, ImageFilter
import alert_card as AC
import x7_photo as XP
import x7_poster as P

CFG = getattr(P, "_cfg_real", P.cfg)
FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "x7_alert_tor_rankin_scott_smith.json")
NOW = 1796400000.0
IT_W = {"id": "h-136cb9cabe8b55", "k": "weather", "r": 7, "fs": "2026-12-06T00:10:00Z", "h": "Tornado Warning for Caddo, LA until 6:45PM CST", "loc": "Caddo, LA, USA", "lat": 32.69, "lon": -93.96}
IT_C = {"id": "h-crime1", "k": "crime", "r": 7, "fs": "2026-12-06T00:10:00Z", "h": "Gunman opens fire at a Dallas mall, 3 killed, 6 injured", "loc": "Dallas, TX, USA",
        "lat": 32.78, "lon": -96.8, "d": "Police say 3 people were killed and 6 injured."}
W2, H2 = AC.W * AC.S, AC.H * AC.S
ROWS = [("WHEN", "9:59–11:00 AM CST · active"), ("WHERE", "Rankin · Scott · Smith Co., MS"), ("STORM", "NE 35 mph · radar-indicated")]


def cfg(**kw):
    return CFG(dict({"X7_STATE": "/tmp/none.json", "X7_VISION": "1", "XAI_API_KEY": "k"}, **kw))


def busy(w=W2, h=H2, alpha=True):
    im = Image.effect_noise((w, h), 64).convert("RGB").filter(ImageFilter.GaussianBlur(1))
    d = ImageDraw.Draw(im)
    for i in range(0, w, 90): d.line((i, 0, i + 300, h), fill=(200, 200, 210), width=3)
    return im.convert("RGBA") if alpha else im


def good_card():
    img, _ = AC.compose(busy(), "TORNADO WARNING", ROWS)
    return AC.jpeg(img), {"kind": "alert_card", "stats": ROWS}


def fut(v):
    f = Future(); f.set_result(v); return f


def stage(it, pk=None, prog=92.0, vetoes=(), verdict=None, pre_photo=None, pin_src=None, card=None, env=None, card_err=None, catalog=(False, "no")):
    out = {"ws": {"where": "x", "when": "y"}, "reasons": [], "link": "https://blackout.network/wire/" + it["id"]}
    if pin_src: out["pin_src"] = pin_src
    c = cfg(**(env or {}))
    verdict = {"score": 9, "legible": True} if verdict is None else verdict
    cards = list(card or [good_card()] * 4)
    side = (lambda *a, **k: (_ for _ in ()).throw(AC.CardError(card_err))) if card_err else (lambda *a, **k: cards[0])
    with mock.patch.object(AC, "card_nws", side_effect=side), mock.patch.object(AC, "card_wire", side_effect=side), mock.patch.object(P, "vision_card", return_value=verdict), \
            mock.patch.object(P, "ledger_dup", return_value=None), mock.patch.object(P, "_catalog_verified", return_value=catalog):
        P._card_stage(out, it, pk, None, None, {}, prog, list(vetoes), c, P.new_state(), NOW, pre_photo=pre_photo)
    return out


class PlaceDriven(unittest.TestCase):
    def pk(self):
        with open(FIX) as f: return P.nws_pack(json.load(f))

    def test_classification(self):
        for it in ({"k": "weather", "h": "x"}, {"k": "quake", "h": "x"}, {"k": "hazard", "h": "x"}, {"k": "infra", "h": "x"}, {"k": "conflict", "h": "x"},
                   {"k": "crime", "h": "Wildfire forces evacuations in Malibu"}, {"k": "crime", "h": "M6.1 earthquake shakes Lima"}, {"k": "wreck", "h": "Flash flooding closes road"}):
            self.assertTrue(P.place_driven(it), it)
        for it in ({"k": "crime", "h": "Gunman opens fire at a Dallas mall"}, {"k": "cyber", "h": "Ransomware hits hospital chain"}, {"k": "uap", "h": "Lights over Ohio"}, {"k": "disease", "h": "Measles outbreak grows"}):
            self.assertFalse(P.place_driven(it), it)
        self.assertTrue(P.place_driven({"k": "crime", "h": "x"}, self.pk()))

    def test_mooringsport_79_never_holds_even_when_radar_evidence_is_weak(self):
        """The radar/GOES evidence score (place 92, weak echo 60, no GOES 60 = 79.0) and a 79 vision-disagreement cap both used to HOLD this."""
        self.assertEqual(round(0.3 * 92 + 0.25 * 60 + 0.15 * 96 + 0.2 * 60 + 10, 1), 79.0)
        for prog in (79.0, 60.0, 0.0):
            o = stage(IT_W, self.pk(), prog=prog, verdict={"score": 7.5, "legible": True})
            self.assertEqual(o["decision"], "post", prog); self.assertEqual(o["verified"], "map card"); self.assertGreaterEqual(o["confidence"], 80.0)

    def test_radar_evidence_vetoes_are_not_card_vetoes(self):
        o = stage(IT_W, self.pk(), prog=0.0, vetoes=["no radar echo inside the warning polygon", "radar frame older than 60 min"])
        self.assertEqual(o["decision"], "post")

    def test_text_veto_skips_never_holds(self):
        o = stage(IT_W, self.pk(), vetoes=["text: links"])
        self.assertEqual(o["decision"], "skip"); self.assertEqual(o["confidence"], 0.0)

    def test_map_card_failing_qa_never_holds(self):
        o = stage(IT_W, self.pk(), verdict={"score": 4, "legible": True})
        self.assertIn(o["decision"], ("skip", "post")); self.assertNotEqual(o["decision"], "hold")

    def test_ringless_nws_alert_posts_its_pinned_map_card(self):
        pk = dict(self.pk(), ring=None)
        o = stage(IT_W, pk, prog=71.5)                       # score_mapcard() is always < 80: this used to hold every ringless warning
        self.assertEqual(o["decision"], "post")

    def test_unverified_catalog_card_no_longer_posts(self):
        o = stage(IT_W, self.pk(), card_err="satellite unavailable", catalog=(False, "catalog card not verifiable"))
        self.assertEqual(o["decision"], "skip"); self.assertIsNone(o["image"]); self.assertIn("catalog card not used", " ".join(o["reasons"]))

    def test_verified_catalog_card_may_post(self):
        o = stage(IT_W, self.pk(), card_err="satellite unavailable", catalog=(True, ""))
        self.assertEqual(o["decision"], "post"); self.assertEqual(o["image_meta"]["kind"], "catalog_fallback"); self.assertEqual(o["verified"], "topic-catalog card (verified)")


class NonPlace(unittest.TestCase):
    def photo(self):
        jpg, meta = good_card()
        meta = dict(meta, third_party=True, source_w=2400, photo_conf=91.0, layout="C_photo")
        return fut({"jpg": jpg, "meta": meta, "log": ["verified"]})

    def test_verified_photo_is_used(self):
        o = stage(IT_C, pre_photo=self.photo(), pin_src="pin")
        self.assertEqual(o["decision"], "post"); self.assertEqual(o["verified"], "photo"); self.assertEqual(o["confidence"], 91.0); self.assertEqual(o["image_meta"]["layout"], "C_photo")

    def test_no_photo_falls_to_exact_pin_map(self):
        o = stage(IT_C, pre_photo=fut({"jpg": None, "log": ["0 free-licence candidate(s)"]}), pin_src="pin")
        self.assertEqual(o["decision"], "post"); self.assertEqual(o["verified"], "map card at exact pin")
        o = stage(IT_C, pre_photo=fut({"jpg": None, "log": []}), pin_src="centroid-city")
        self.assertEqual(o["decision"], "post")

    def test_no_photo_and_only_a_state_centroid_skips_quietly(self):
        for src in ("centroid-state", "centroid-country", None):
            o = stage(IT_C, pre_photo=fut({"jpg": None, "log": []}), pin_src=src)
            self.assertEqual(o["decision"], "skip", src); self.assertIsNone(o["image"])

    def test_map_fallback_switch(self):
        with mock.patch.dict(os.environ, {"X7_NONPLACE_MAP": "0"}):
            o = stage(IT_C, pre_photo=fut({"jpg": None, "log": []}), pin_src="pin")
        self.assertEqual(o["decision"], "skip")

    def test_photo_card_that_fails_card_qa_falls_back_not_posts_the_photo(self):
        o = stage(IT_C, pre_photo=self.photo(), pin_src="pin", verdict={"score": 5, "legible": True})
        self.assertNotEqual(o["image_meta"].get("layout"), "C_photo")

    def test_photo_card_with_no_vision_never_posts_as_a_photo(self):
        out = {"ws": {"where": "x", "when": "y"}, "reasons": []}
        with mock.patch.object(P, "vision_card", return_value=None), mock.patch.object(P, "ledger_dup", return_value=None), mock.patch.object(AC, "card_wire", side_effect=AC.CardError("x")):
            P._card_stage(out, IT_C, None, None, None, {}, 92.0, [], cfg(), P.new_state(), NOW, pre_photo=self.photo())
        self.assertNotEqual((out.get("image_meta") or {}).get("layout"), "C_photo")

    def test_photo_search_off_never_waits_for_a_photo(self):
        o = stage(IT_C, pre_photo=self.photo(), pin_src="pin", env={"X7_PHOTO_SEARCH": "0"})
        self.assertEqual(o["verified"], "map card at exact pin")

    def test_duplicate_photo_card_is_rejected(self):
        out = {"ws": {"where": "x", "when": "y"}, "reasons": []}
        with mock.patch.object(P, "vision_card", return_value={"score": 9, "legible": True}), mock.patch.object(P, "ledger_dup", return_value={"why": "near-duplicate", "story": "h-old"}), \
                mock.patch.object(P, "_catalog_verified", return_value=(False, "x")), mock.patch.object(AC, "card_wire", return_value=good_card()):
            P._card_stage(out, IT_C, None, None, None, {}, 92.0, [], cfg(), P.new_state(), NOW, pre_photo=self.photo())
        self.assertEqual(out["decision"], "skip")      # the photo card repeats a used image and so does the fallback map: nothing posts


class PhotoVerify(unittest.TestCase):
    V = {"subject_match": True, "event_type_match": True, "place_match": "yes", "contradicts_story": False, "identifiable_person": False, "gore": False,
         "watermark_or_logo": False, "credit_text": False, "burned_text": False, "looks_wonderful": 88, "confidence": 92}
    CAND = {"title": "Dallas Police car parked.jpg", "text": "Dallas Police car parked Texas", "license": "CC BY-SA 4.0", "w": 6500, "h": 4333}

    def test_decide_requires_everything(self):
        self.assertTrue(XP.decide(IT_C, self.CAND, self.V)[0])
        for k, bad in (("confidence", 84), ("subject_match", False), ("event_type_match", False), ("contradicts_story", True), ("identifiable_person", True), ("gore", True),
                       ("watermark_or_logo", True), ("credit_text", True), ("burned_text", True), ("looks_wonderful", 60), ("place_match", "no")):
            ok, why = XP.decide(IT_C, self.CAND, dict(self.V, **{k: bad})); self.assertFalse(ok, k)
        self.assertFalse(XP.decide(IT_C, self.CAND, None)[0])
        self.assertFalse(XP.decide(IT_C, self.CAND, {k: v for k, v in self.V.items() if k != "contradicts_story"})[0])      # a missing field is not a pass

    def test_place_is_confirmed_by_metadata_or_vision(self):
        generic = dict(self.CAND, title="Police car.jpg", text="Police car")
        self.assertFalse(XP.decide(IT_C, generic, dict(self.V, place_match="unknown"))[0])
        self.assertTrue(XP.decide(IT_C, generic, dict(self.V, place_match="yes"))[0])
        self.assertTrue(XP.decide(IT_C, self.CAND, dict(self.V, place_match="unknown"))[0])
        self.assertTrue(XP.decide(dict(IT_C, k="cyber", loc="Dallas, TX, USA"), generic, dict(self.V, place_match="unknown"))[0])   # place-less kinds do not need a place

    def test_free_licences_only(self):
        for lic in ("CC BY-SA 4.0", "CC BY 2.0", "CC0", "Public domain", "PDM", "U.S. Government work"): self.assertTrue(XP.free_license(lic), lic)
        for lic in ("CC BY-NC 2.0", "CC BY-ND 4.0", "CC BY-NC-SA 3.0", "All rights reserved", "", None): self.assertFalse(XP.free_license(lic), lic)

    def test_search_filters_non_photos_small_portrait_and_unfree(self):
        rows = [dict(src="commons", title="a.jpg", url="https://x/a.jpg", w=4000, h=3000, mime="image/jpeg", license="CC BY 4.0", text=""),
                dict(src="commons", title="logo.jpg", url="https://x/b.jpg", w=4000, h=3000, mime="image/jpeg", license="CC BY 4.0", text=""),
                dict(src="commons", title="c.jpg", url="https://x/c.jpg", w=1000, h=700, mime="image/jpeg", license="CC BY 4.0", text=""),
                dict(src="commons", title="d.jpg", url="https://x/d.jpg", w=3000, h=4000, mime="image/jpeg", license="CC BY 4.0", text=""),
                dict(src="commons", title="e.jpg", url="https://x/e.jpg", w=4000, h=3000, mime="image/jpeg", license="CC BY-NC 4.0", text=""),
                dict(src="commons", title="f.png", url="https://x/f.png", w=4000, h=3000, mime="image/png", license="CC0", text="")]
        with mock.patch.object(XP, "_commons", return_value=rows), mock.patch.object(XP, "_openverse", return_value=[]):
            got = XP.search(IT_C)
        self.assertEqual([g["title"] for g in got], ["a.jpg"])

    def test_pick_takes_first_verified_and_skips_used_and_unverified(self):
        cands = [dict(self.CAND, title="used", url="https://x/1.jpg", orig="https://x/1.jpg", src="commons"), dict(self.CAND, title="bad", url="https://x/2.jpg", orig="https://x/2.jpg", src="commons"),
                 dict(self.CAND, title="good", url="https://x/3.jpg", orig="https://x/3.jpg", src="commons")]
        jpg = b"\xff\xd8\xff" + b"0" * 100
        vis = lambda body, line: self.V if b"" == b"" and "good" in line else dict(self.V, contradicts_story=True)
        dup = lambda u, b: {"why": "url"} if u.endswith("1.jpg") else None
        c, body, v, log = XP.pick(IT_C, cands, vis, lambda u: jpg, dup)
        self.assertEqual(c["title"], "good"); self.assertEqual(len(log), 3); self.assertIn("VERIFIED", log[2])
        c, body, v, log = XP.pick(IT_C, cands[:2], vis, lambda u: jpg, dup)
        self.assertIsNone(c)

    def test_cover_crop_never_upscales_and_is_2400_wide(self):
        b = io.BytesIO(); busy(3200, 2000, False).convert("RGB").save(b, "JPEG", quality=90)
        self.assertEqual(XP.cover_crop(b.getvalue()).size, (2400, 1260))
        b = io.BytesIO(); busy(1700, 900, False).convert("RGB").save(b, "JPEG", quality=90)
        with self.assertRaises(ValueError): XP.cover_crop(b.getvalue())

    def test_queries_name_the_place_and_the_event(self):
        q = XP.queries(IT_C)
        self.assertTrue(all("Dallas" in x for x in q[:3]) and any("police" in x for x in q))


class CatalogVerify(unittest.TestCase):
    OUT = {"link": "https://blackout.network/wire/h-1", "ws": {"where": "x", "when": "y"}}

    def run_it(self, vis=(90.0, [], {"looks_wonderful": 90}), gate=(True, [], {}), dup=None, page_err=None):
        c = cfg()
        pg = mock.Mock(side_effect=page_err) if page_err else mock.Mock(return_value=("https://blackout.network/og/x.jpg", b"\xff\xd8" + b"0" * 100))
        with mock.patch.object(P, "_page_card_image", pg), mock.patch.object(P.SI, "gate", return_value=gate), mock.patch.object(P, "vision_check", return_value=vis), \
                mock.patch.object(P, "ledger_dup", return_value=dup):
            return P._catalog_verified(IT_W, self.OUT, c, P.new_state())

    def test_verified_when_gate_vision_and_ledger_all_pass(self):
        self.assertEqual(self.run_it(), (True, ""))

    def test_each_failure_blocks_it(self):
        self.assertFalse(self.run_it(vis=(70.0, [], {"looks_wonderful": 90}))[0])          # does not clearly illustrate the story
        self.assertFalse(self.run_it(vis=(None, [], None))[0])                             # vision unavailable: cannot verify
        self.assertFalse(self.run_it(gate=(False, ["blurry"], {}))[0])
        self.assertFalse(self.run_it(dup={"why": "url", "story": "h-old"})[0])             # a repeat of a used image
        self.assertFalse(self.run_it(page_err=OSError("down"))[0])


class BuildAndPoll(unittest.TestCase):
    def test_build_error_is_a_skip_not_a_hold(self):
        c = cfg()
        with mock.patch.object(P, "alert_url", side_effect=RuntimeError("boom")):
            b = P.build(dict(IT_W, l=[{"s": "weather.gov", "u": "https://api.weather.gov/alerts/x"}]), c, P.new_state())
        self.assertEqual(b["decision"], "skip")

    def test_where_line_that_does_not_fit_is_shortened_not_a_failed_card(self):
        d = ImageDraw.Draw(Image.new("RGBA", (W2, H2)))
        rows = [("WHEN", "5:10–6:45 PM CST · active"), ("WHERE", "Caddo · Bossier · Webster · Claiborne · Bienville Parish, LA"), ("STORM", "NE 35 mph · radar-indicated")]
        img, info = AC.compose(busy(), "TORNADO WARNING", rows)
        self.assertEqual(img.size, (1200, 630))

    def test_no_code_path_can_send_a_hold_email(self):
        src = open(P.__file__).read()
        self.assertNotIn('"kind": "hold"', src); self.assertNotIn("def open_hold", src); self.assertNotIn("hold_ttl_min", src)


if __name__ == "__main__":
    unittest.main()
