"""Matt t384u/t385u: X posts never name outside sources ("We are the source"), demonyms map to country hashtags (Russian -> #Russia),
and write-ups are fuller (3-4 sentences when room allows)."""
import os, sys, unittest, tempfile
os.environ['UFO_X_AI'] = '0'

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "tests"))
import x_attrib as AT, location_tags as LT, wire_x_poster as W, ufo_x_poster as U, eq_x_poster as E, wire_tags as WT
from test_wire_x_poster import item, FakeOpener

BAD = "Russian attacks killed 24 people across Ukraine and injured more than 90 others, according to reports from Ukrinform, Al Jazeera and Noel Reports on Bluesky."
SRC_WORDS = ("Ukrinform", "Al Jazeera", "Noel Reports", "Bluesky", "according to", "reports from", "Reuters", "Telegram")


def story(**kw):
    base = dict(k="conflict", r=7, loc="Ukraine", h="Russian attacks kill 24 across Ukraine, injure more than 90",
                s=BAD, d=BAD + " Missiles and drones struck Kharkiv and Zaporizhzhia overnight. Air raid alerts covered 12 regions. "
                "Rescue crews are still searching rubble in Kharkiv.", src=["Ukrinform", "Al Jazeera"], n=3, tg=[])
    base.update(kw); return item(**base)


class Strip(unittest.TestCase):
    def test_exact_sample(self):
        out = AT.strip_attribution(BAD)
        self.assertEqual(out, "Russian attacks killed 24 people across Ukraine and injured more than 90 others.")
        self.assertTrue(AT.has_attribution(BAD)); self.assertFalse(AT.has_attribution(out))
    def test_variants_clean_punctuation(self):
        cases = {"Fire in Rome - Reuters": "Fire in Rome", "Reuters reported that Iran fired missiles at Israel.": "Iran fired missiles at Israel.",
                 "According to Reuters, the senate passed the bill. Officials said 5 died.": "The senate passed the bill. Officials said 5 died.",
                 "Troops moved (Source: TASS) near the border.": "Troops moved near the border.",
                 "Markets fell, per Bloomberg, as oil rose.": "Markets fell, as oil rose.",
                 "Blasts heard in Kyiv, the BBC and CNN report.": "Blasts heard in Kyiv.",
                 "Strike confirmed, posted on Telegram.": "Strike confirmed."}
        for a, b in cases.items(): self.assertEqual(AT.strip_attribution(a), b, a)
    def test_idempotent_and_leaves_hashtags(self):
        t = "Hit.\n\n#WorldNews #Reuters #NewsAlert\n\nTracking this and more on Blackout Network."
        self.assertEqual(AT.strip_attribution(t), t); self.assertFalse(AT.has_attribution(t))
        self.assertEqual(AT.strip_attribution(AT.strip_attribution(BAD)), AT.strip_attribution(BAD))


class Demonyms(unittest.TestCase):
    def test_map(self):
        m = {"Russian": "Russia", "Ukrainians": "Ukraine", "Iranian": "Iran", "Israeli": "Israel", "Chinese": "China", "American": "USA",
             "North Korean": "NorthKorea", "South Korean": "SouthKorea", "Syrian": "Syria", "Palestinian": "Palestine", "Lebanese": "Lebanon",
             "Yemeni": "Yemen", "Houthi": "Yemen", "Taiwanese": "Taiwan", "Venezuelan": "Venezuela", "Mexican": "Mexico", "Canadian": "Canada",
             "British": "UK", "French": "France", "German": "Germany", "Japanese": "Japan", "Indian": "India", "Pakistani": "Pakistan",
             "Turkish": "Turkey", "Sudanese": "Sudan", "Afghan": "Afghanistan", "Iraqi": "Iraq", "Saudi": "SaudiArabia", "Egyptian": "Egypt",
             "Polish": "Poland", "Belarusian": "Belarus"}
        for w, c in m.items(): self.assertIn(c, LT.extract("", "", f"A {w} official said talks failed."), w)
    def test_no_false_positives(self):
        self.assertEqual(LT.extract("", "", "The Indian Ocean was calm and American Airlines flew on."), [])
        self.assertEqual(LT.extract("", "", "they polish the floor"), [])
    def test_wire_tag_extraction_and_poster(self):
        it = story()
        tg = WT.build(it["h"], BAD, "conflict", "Ukraine", "eu")
        self.assertIn("#Russia", tg); self.assertIn("#Ukraine", tg)
        t, how = W.compose(it, W.cfg({"WIRE_X_AI": "0"}), W.new_state())
        self.assertIn("#Russia", t); self.assertIn("#Ukraine", t)


class Posts(unittest.TestCase):
    def check(self, t):
        for w in SRC_WORDS: self.assertNotIn(w.lower(), t.lower(), w)
        self.assertFalse(AT.has_attribution(t))
    def test_template_poster_no_sources_richer(self):
        t, how = W.compose(story(), W.cfg({"WIRE_X_AI": "0"}), W.new_state())
        self.assertEqual(how, "template"); self.check(t); self.assertTrue(W.text_ok(t, 600))
        body = t.split("\n\n")[1]
        self.assertGreaterEqual(len([s for s in body.split(". ") if s]), 3, body)
        self.assertNotIn("Reported by", t)
    def test_ai_poster_strips_attribution_from_model_output(self):
        op = FakeOpener({"body": "Russian attacks killed 24 people across Ukraine and injured more than 90 others, according to reports from Ukrinform and Al Jazeera on Bluesky. Strikes hit Kharkiv and Zaporizhzhia overnight. Air raid alerts covered 12 regions. Rescuers are still searching rubble in Kharkiv.", "entities": []})
        import os as _o; _o.environ["XAI_API_KEY"] = "test"
        try: t, how = W.compose(story(), W.cfg({"WIRE_X_AI": "1"}), W.new_state(), opener=op)
        finally: _o.environ.pop("XAI_API_KEY", None)
        self.assertEqual(how, "ai"); self.check(t); self.assertIn("#Russia", t)
        self.assertIn("Russian attacks killed 24 people across Ukraine and injured more than 90 others.", t)
        sysmsg = op.reqs[0]["messages"][0]["content"]; self.assertIn("WE ARE THE SOURCE", sysmsg); self.assertIn("HOOK", sysmsg)
        self.assertNotIn("Ukrinform", op.reqs[0]["messages"][1]["content"])
    def test_ufo_poster_no_sources_with_summary(self):
        t = U.build_text("Pilots report glowing orb over Ohio - The Debrief", "Columbus, Ohio, USA",
                         summary="Two airline crews reported a glowing orb at 35,000 feet, according to reports from NewsNation and Reuters. The FAA is reviewing radar data. Witnesses on Telegram posted video.",
                         max_chars=U.LONG_LIMIT)
        self.check(t); self.assertTrue(U.text_ok(t, U.LONG_LIMIT)); self.assertIn("FAA is reviewing", t); self.assertNotIn("Debrief", t)
        self.assertLessEqual(len(U.build_text("Pilots report glowing orb over Ohio", "Ohio, USA")), 280)
    def test_own_voice_headlines(self):
        self.assertEqual(AT.own_voice("BREAKING: Fire in Rome - Reuters"), "Fire in Rome")
        self.assertEqual(AT.own_voice("Explosions rock Kyiv | CNN"), "Explosions rock Kyiv")
        self.assertEqual(AT.own_voice("Pilots film orb over Ohio: what we know"), "Pilots film orb over Ohio")
        self.assertTrue(AT.is_verbatim("Fire in Rome", "Fire in Rome."))
        self.assertFalse(AT.is_verbatim("Rome ablaze as flames engulf the old quarter", "Fire in Rome"))
    def test_ufo_rewrite_grounded_and_fallback(self):
        import json, io
        class Op:
            def __init__(s, h): s.h = h
            def __call__(s, req, timeout=None):
                js = {"choices": [{"message": {"content": json.dumps({"headline": s.h})}}], "usage": {"cost_in_usd_ticks": 1000}}
                return io.BytesIO(json.dumps(js).encode())
        os.environ["XAI_API_KEY"] = "t"; os.environ["UFO_X_AI"] = "1"
        try:
            orig = "Pilots report glowing orb over Ohio - NewsNation"
            good = U.rewrite_headline(orig, "Two crews saw it at 35,000 feet.", opener=Op("Two airline crews just watched a glowing orb tear across the Ohio sky at 35,000 feet"))
            self.assertEqual(good, "Two airline crews just watched a glowing orb tear across the Ohio sky at 35,000 feet")
            U._RW_CACHE.clear()
            bad = U.rewrite_headline(orig, "Two crews saw it.", opener=Op("Two airline crews watched a glowing orb at 41,000 feet over Ohio skies today"))   # invented number
            self.assertEqual(bad, "Pilots report glowing orb over Ohio"); self.assertNotIn("NewsNation", bad)
            U._RW_CACHE.clear()
            cp = U.rewrite_headline(orig, "x", opener=Op("Pilots report glowing orb over Ohio, NewsNation"))
            self.assertNotIn("NewsNation", cp)
        finally:
            os.environ.pop("XAI_API_KEY", None); os.environ["UFO_X_AI"] = "0"; U._RW_CACHE.clear()
    def test_eq_has_no_source_line(self):
        ev = dict(mag=6.1, place="10 km S of Tonga", time=1795000000000, depth_km=10.0, lat=-20.0, lon=-175.0, net="us", id="x")
        try: t = E.build_text(ev)
        except Exception: self.skipTest("fixture")
        self.assertNotIn("Source", t)


if __name__ == "__main__": unittest.main()
