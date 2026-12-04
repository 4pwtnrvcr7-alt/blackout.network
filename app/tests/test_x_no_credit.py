"""Dec 3 2026 (Matt t417u: "No sources ever here. No credit here. Ever. Site only."): no X post text may carry any credit, known outlet or not."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import x_attrib as A

BLOOM = ("Three men have been charged in connection with a shooting that killed a 19-year-old cheerleader and injured eight others near Illinois "
         "Wesleyan University in Bloomington, Illinois, United States, according to CBS Chicago.")
BLOOM_OUT = BLOOM.replace(", according to CBS Chicago", "")

CASES = [
    (BLOOM, BLOOM_OUT),
    ("Man shot, according to WESH 2.", "Man shot."),
    ("Man shot, according to local reports.", "Man shot."),
    ("Man shot, according to Fox 35 Orlando.", "Man shot."),
    ("Man shot, according to KSAT.", "Man shot."),
    ("According to officials, three men were charged.", "Three men were charged."),
    ("According to Reuters, port blast kills 3.", "Port blast kills 3."),
    ("Blast hits port, per Reuters.", "Blast hits port."),
    ("Crash kills 2, via @someone.", "Crash kills 2."),
    ("Crash kills 2, via Bluesky.", "Crash kills 2."),
    ("Ship sinks, as reported by Al Jazeera and BBC.", "Ship sinks."),
    ("Ship sinks, reported by NBC 5 Chicago.", "Ship sinks."),
    ("Strike hits camp, citing Bloomberg reports.", "Strike hits camp."),
    ("Two dead, a source told Fox News.", "Two dead."),
    ("Two dead, sources told The New York Times.", "Two dead."),
    ("Leak confirmed, confirmed to CNN.", "Leak confirmed."),
    ("Documents show delay, obtained by The Washington Post.", "Documents show delay."),
    ("Quake hits Chile (AP)", "Quake hits Chile"),
    ("Quake hits Chile (Reuters)", "Quake hits Chile"),
    ("Fire in Ohio (WESH 2)", "Fire in Ohio"),
    ("Crash near Tampa - Fox 13", "Crash near Tampa"),
    ("Charged per Reuters in connection with a shooting.", "Charged in connection with a shooting."),
    ("Fire kills two, the Chicago Tribune reports.", "Fire kills two."),
    ("Fire kills two, according to the Daily Gazette and local media.", "Fire kills two."),
    ("Man shot, according to police. Suspect at large.", "Man shot. Suspect at large."),
    ("Hong Kong police arrested 13 people, the South China Morning Post has learned.", "Hong Kong police arrested 13 people."),
    ("Android Multiple Vulnerabilities in Hong Kong. Via HKCERT security bulletins.", "Android Multiple Vulnerabilities in Hong Kong."),
]

KEEP = ["Mayor said the city is safe.", "Cost is $5 per capita.", "Police say a man was shot in Paris (France).", "UFO seen over Lancaster (PA).",
        "Trump told Congress the plan is final.", "Fed raises rates, citing inflation.", "Powerful M6.1 quake strikes off Chile.",
        "CRIME REPORTED \u2014 Bloomington, IL, USA", "M5.1 Earthquake \u2014 Chile", "Three arrested in Houston, Texas, USA.",
        "Biden told Putin to withdraw. The US responded in kind."]


class NoCredit(unittest.TestCase):
    def test_cases(self):
        for src, want in CASES:
            got = A.strip_attribution(src)
            self.assertEqual(got, want, src)
            self.assertFalse(A.leaks(got), src)
            self.assertEqual(A.gate(got), got, "idempotent: " + src)

    def test_bloomington_exact(self):
        post = f"CRIME REPORTED \u2014 Bloomington, IL, USA\n\n{BLOOM}\n\n#Bloomington #Illinois #USA #Crime #ActiveShooter"
        out = A.gate(post)
        self.assertNotIn("CBS", out); self.assertNotIn("according", out)
        self.assertIn("CRIME REPORTED \u2014 Bloomington, IL, USA", out)
        self.assertIn("#Bloomington #Illinois #USA #Crime #ActiveShooter", out)
        self.assertIn(BLOOM_OUT, out)

    def test_normal_sentences_untouched(self):
        for t in KEEP: self.assertEqual(A.gate(t), t, t)

    def test_leaks_detects(self):
        self.assertTrue(A.leaks("Man shot, according to CBS Chicago."))
        self.assertTrue(A.leaks("Man shot, via @x."))
        self.assertFalse(A.leaks("Man shot in Chicago.\n\n#Chicago"))

    def test_create_post_refuses_and_strips(self):
        import eq_x_poster as X
        sent = {}
        class R:
            status_code = 201
            def json(self): return {"data": {"id": "1"}}
            text = "{}"
        class Rq:
            def post(self, url, **kw): sent.update(kw); return R()
        orig = X.auth_header
        X.auth_header = lambda *a, **k: {}
        try:
            try: X.create_post(Rq(), "oauth1", {}, BLOOM + "\n\n#A #B", "m")
            except Exception: pass
            if sent: self.assertNotIn("CBS", sent["json"]["text"])
        finally:
            X.auth_header = orig


class ImageFiller(unittest.TestCase):
    """Matt t456u: canned image / AI / screenshot disclaimers must never ship on an X post."""

    STRIP = [
        "Above is an ai image to suggest what they saw.",
        "Below is an AI-generated image.",
        "The image above is illustrative.",
        "This is an AI-generated image.",
        "Image is illustrative.",
        "This image was generated by AI.",
        "Artist's impression of what they saw.",
        "For illustration purposes only.",
        "100% authentic photos, above screenshot added sharpness only.",
        "The image below is an artist's impression.",
    ]
    KEEP = KEEP + [
        "The Pentagon released an AI-generated image in a new report.",
        "Witnesses said the lights moved in a tight formation over Kansas City.",
    ]

    def test_strip_filler_sentences(self):
        for s in self.STRIP:
            self.assertTrue(A.has_image_filler(s), s)
            self.assertEqual(A.strip_image_filler(s), "")
            self.assertEqual(A.sanitize_post_text(s), "")
            self.assertEqual(A.gate(s), "")

    def test_keep_real_news_and_normal_sentences(self):
        for s in self.KEEP:
            self.assertFalse(A.has_image_filler(s), s)
            self.assertEqual(A.gate(s), s, s)

    def test_kansas_city_live_post_body(self):
        post = ("Fast blue lights streak across Kansas City sky in tight formation.\n\n"
                "Above is an ai image to suggest what they saw.\n\n"
                "#UFO #UAP #KansasCity #Missouri #USA #Kansas #Aliens\n\n"
                "Tracking this and more on Blackout Network.")
        out = A.gate(post)
        self.assertNotIn("ai image", out.lower())
        self.assertNotIn("suggest what they saw", out.lower())
        self.assertIn("Fast blue lights streak across Kansas City sky in tight formation.", out)
        self.assertIn("#UFO #UAP #KansasCity #Missouri #USA #Kansas #Aliens", out)
        self.assertTrue(out.endswith("Tracking this and more on Blackout Network."))
        self.assertFalse(A.has_image_filler(out))
        self.assertFalse(A.leaks(out))

    def test_attribution_and_filler_together(self):
        src = "Above is an ai image to suggest what they saw. Fast blue lights streak across the sky, according to CBS Chicago."
        out = A.sanitize_post_text(src)
        self.assertEqual(out, "Fast blue lights streak across the sky.")
        self.assertNotIn("CBS", out)
        self.assertNotIn("according", out)
        self.assertNotIn("ai image", out.lower())

    def test_create_post_strips_filler(self):
        import eq_x_poster as X
        sent = {}
        class R:
            status_code = 201
            def json(self): return {"data": {"id": "1"}}
            text = "{}"
        class Rq:
            def post(self, url, **kw): sent.update(kw); return R()
        orig = X.auth_header
        X.auth_header = lambda *a, **k: {}
        body = ("Fast blue lights streak across Kansas City sky in tight formation.\n\n"
                "Above is an ai image to suggest what they saw.\n\n"
                "#UFO #UAP #Alien #Extraterrestrial #ET #KansasCity #Missouri #USA")
        try:
            try: X.create_post(Rq(), "oauth1", {}, body, "m")
            except Exception: pass
            self.assertTrue(sent)
            text = sent["json"]["text"]
            self.assertNotIn("ai image", text.lower())
            self.assertIn("Fast blue lights", text)
        finally:
            X.auth_header = orig


if __name__ == "__main__":
    unittest.main()
