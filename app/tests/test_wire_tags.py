"""wire_tags: every Wire story carries >= 5 deterministic tags in the order location, subject, people, companies, viral SEO
(Matt t288u, Dec 2 2026). Offline, no network, no database."""
import os, re, sys, time, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_tags as W

# (title, summary, category, location label, region key)
SAMPLES = [
    ("M5.0 Earthquake - 264 km WSW of Adak, Alaska", "", "quake", "264 km WSW of Adak, Alaska, USA", "na"),
    ("Strong quake hits near Tokyo, tsunami not expected", "JMA said the magnitude was 6.1", "quake", "Tokyo, Japan", "as"),
    ("Man shot at Sanford gas station, police say", "Sanford Police Department said the suspect fled", "crime", "Sanford, FL, USA", "na"),
    ("Two arrested after stabbing in Manchester", "", "crime", "Manchester, England, United Kingdom", "eu"),
    ("Trump says Putin agreed to ceasefire talks as NATO warns of Russian drone strikes", "Zelensky said Kyiv is ready.", "conflict", "", "eu"),
    ("Senate passes funding bill, Sen. Chuck Schumer blasts GOP", "", "politics", "Washington, DC, USA", "na"),
    ("Glowing orbs filmed over Phoenix by residents", "Witnesses report a UFO", "uap", "Phoenix, AZ, USA", "na"),
    ("Hackers breach Acme Corp, ransomware demand follows", "CISA warns of the campaign", "cyber", "", "gl"),
    ("OpenAI and Microsoft expand partnership as Nvidia stock jumps", "Sam Altman said the AI deal is larger", "markets", "", "gl"),
    ("Elon Musk says SpaceX Starship will launch next week", "NASA confirmed the schedule", "space", "Boca Chica, TX, USA", "na"),
    ("Flash Flood Warning for Yavapai, AZ, USA until 8:00AM MST", "", "weather", "Yavapai, AZ, USA", "na"),
    ("Floods hit parts of Britain as half a month's rain falls in 40 hours", "", "weather", "United Kingdom", "eu"),
    ("UK meningitis outbreak as five cases found across three schools", "Health officials urged vigilance", "disease", "United Kingdom", "eu"),
    ("Bus crashes into drain and overturns in Thailand", "", "wreck", "Thailand", "as"),
    ("Firefighters battle early morning fire in Dayton neighborhood", "", "hazard", "Dayton, OH, USA", "na"),
    ("Tear gas and water cannons allowed on New Year's Eve for first time", "", "unrest", "", "gl"),
    ("Something happened somewhere", "", "other", "", "gl"),
    ("Ukraine SitRep: Russian shelling continues near Kharkiv", "", "conflict", "Kharkiv, Ukraine", "eu"),
    ("Tijuana floods after El Nino storm", "Heavy rain flooded Tijuana", "weather", "Tijuana, Baja California, Mexico", "na"),
    ("", "", "", "", ""),
]

def names(tags):
    return [t.lstrip("#") for t in tags]

class AtLeastFive(unittest.TestCase):
    def test_every_sample_has_at_least_five_and_at_most_seven(self):
        for s in SAMPLES:
            tg = W.build(*s)
            self.assertGreaterEqual(len(tg), 5, (s, tg))
            self.assertLessEqual(len(tg), 7, (s, tg))

    def test_every_category_key(self):
        for cat in ("conflict", "politics", "scandal", "unrest", "crime", "deaths", "people", "patents", "disease", "quake", "weather",
                    "wreck", "infra", "hazard", "space", "cyber", "markets", "uap", "faith", "other", "", None, "unknown-new-cat"):
            for loc in ("", "Paris, France", "Not listed", "Global"):
                tg = W.build("Headline about nothing in particular", "", cat, loc, "")
                self.assertGreaterEqual(len(tg), 5, (cat, loc, tg))

    def test_empty_and_junk_inputs_still_five(self):
        for args in (("", "", "", "", ""), (None, None, None, None, None), ("!!!", "???", "x", "12345", "zz"), ("A" * 5000, "B" * 5000, "crime", "C" * 500, "")):
            self.assertGreaterEqual(len(W.build(*args)), 5)

class Order(unittest.TestCase):
    def test_location_first_then_subject_then_people_then_companies_then_seo(self):
        tg = names(W.build("Trump says Putin agreed to talks as NATO warns of drone strikes near Kyiv", "Zelensky said Kyiv is ready", "conflict", "Kyiv, Ukraine", "eu"))
        pos = {t: i for i, t in enumerate(tg)}
        self.assertEqual(tg[:2], ["Kyiv", "Ukraine"])
        self.assertLess(pos["Ukraine"], pos["Conflict"])
        self.assertLess(pos["Conflict"], pos["DonaldTrump"])
        self.assertLess(pos["DonaldTrump"], pos["VladimirPutin"])
        self.assertIn("WorldNews", tg[pos["VladimirPutin"] + 1:])   # viral SEO always last
        self.assertNotIn("Kremlin", tg)

    def test_companies_after_people(self):
        tg = names(W.build("OpenAI and Microsoft expand partnership", "Sam Altman said the deal is larger", "other", "San Francisco, CA, USA", "na"))
        self.assertEqual(tg[:3], ["SanFrancisco", "California", "USA"])
        self.assertLess(tg.index("SamAltman"), tg.index("OpenAI"))
        self.assertLess(tg.index("OpenAI"), tg.index("Microsoft")) if "Microsoft" in tg else None

    def test_viral_seo_slot_is_never_empty(self):
        for s in SAMPLES:
            tg = names(W.build(*s))
            seo = set(W._SEO_GENERIC) | {t for v in W._SEO_BY_SUBJECT.values() for t in v} | {t for v in W._SEO_BY_CAT.values() for t in v}
            self.assertIn(tg[-1], seo, (s, tg))

    def test_city_state_country_order(self):
        self.assertEqual(names(W.build("Man shot", "", "crime", "Sanford, FL, USA", "na"))[:4], ["Sanford", "Florida", "USA", "Crime"])
        self.assertEqual(names(W.build("Quake", "", "quake", "Tokyo, Japan", "as"))[:3], ["Tokyo", "Japan", "Earthquake"])
        self.assertEqual(names(W.build("Flood", "", "weather", "Tijuana, Baja California, Mexico", "na"))[:4], ["Tijuana", "BajaCalifornia", "Mexico", "SevereWeather"])
        self.assertEqual(names(W.build("Stabbing", "", "crime", "Manchester, England, United Kingdom", "eu"))[:4], ["Manchester", "England", "UK", "Crime"])

class Location(unittest.TestCase):
    def test_no_location_leads_with_global(self):
        for loc in ("", "Not listed", "Global", None):
            tg = W.build("Over 500 attacks on police reported in 11 months", "", "crime", loc, "gl")
            self.assertEqual(tg[0], "#Global", tg)
            self.assertGreaterEqual(len(tg), 5)

    def test_place_taken_from_title_when_label_missing(self):
        tg = names(W.build("Man shot at Sanford, FL gas station", "", "crime", "", ""))
        self.assertEqual(tg[:3], ["Sanford", "Florida", "USA"])
        tg = names(W.build("Strong earthquake shakes Tokyo", "", "quake", "", ""))
        self.assertEqual(tg[:2], ["Tokyo", "Japan"])
        tg = names(W.build("Wildfire forces evacuations across California", "", "weather", "", ""))
        self.assertEqual(tg[:2], ["California", "USA"])

    def test_country_only_gets_region(self):
        tg = names(W.build("Cyber drill", "", "cyber", "Qatar", "me"))
        self.assertEqual(tg[:2], ["Qatar", "MiddleEast"])

    def test_distance_prefix_and_dc(self):
        self.assertEqual(names(W.build("M4.5 quake", "", "quake", "15 km WSW of Mamurras, Albania", "eu"))[:2], ["Mamurras", "Albania"])
        self.assertEqual(names(W.build("Protest", "", "unrest", "Washington, DC, USA", "na"))[:3], ["WashingtonDC", "DC", "USA"])

    def test_overlong_region_is_dropped_not_posted(self):
        tg = names(W.build("Story", "", "crime", "Datu Piang, Autonomous Region in Muslim Mindanao, Philippines", "as"))
        self.assertEqual(tg[:2], ["DatuPiang", "Philippines"])
        self.assertEqual(tg[2], "Crime")
        self.assertFalse(any("Autonomous" in t or "Mindanao" in t or len(t) > 18 for t in tg), tg)

class Subject(unittest.TestCase):
    def test_category_maps_to_subject(self):
        want = {"quake": "Earthquake", "crime": "Crime", "politics": "Politics", "uap": "UFO", "weather": "SevereWeather", "conflict": "Conflict",
                "markets": "Markets", "disease": "Health", "hazard": "Emergency", "cyber": "Cybersecurity"}
        for cat, subj in want.items():
            tg = names(W.build("Plain headline", "", cat, "Paris, France", "eu"))
            self.assertEqual(tg[2], subj, (cat, tg))

    def test_uap_story_carries_ufo_and_uap(self):
        tg = names(W.build("Glowing orbs over Phoenix", "", "uap", "Phoenix, AZ, USA", "na"))
        self.assertEqual(tg[3:5], ["UFO", "UAP"])

    def test_cyberattack_when_attack_words_present(self):
        self.assertEqual(names(W.build("Hackers hit hospital network", "", "cyber", "Dallas, TX, USA", "na"))[3], "Cyberattack")

    def test_specific_secondary(self):
        tg = names(W.build("Wildfire burns homes", "", "weather", "Maui, HI, USA", "na"))
        self.assertIn("Wildfire", tg[:6])
        tg = names(W.build("Plane crash kills two", "", "wreck", "Denver, CO, USA", "na"))
        self.assertEqual(tg[3:5], ["Crash", "Aviation"])

class People(unittest.TestCase):
    def test_public_figures_pascal_case(self):
        tg = names(W.build("Donald Trump meets Vladimir Putin and Elon Musk", "", "politics", "Washington, DC, USA", "na"))
        self.assertIn("DonaldTrump", tg)
        self.assertIn("VladimirPutin", tg)
        tg = names(W.build("Elon Musk unveils new rocket", "", "space", "Texas, USA", "na"))
        self.assertIn("ElonMusk", tg)

    def test_honorific_and_attribution(self):
        self.assertIn("ChuckSchumer", names(W.build("Sen. Chuck Schumer blasts GOP", "", "politics", "Washington, DC, USA", "na")))
        self.assertIn("MarkRutte", names(W.build("NATO chief Mark Rutte said allies will respond", "", "conflict", "Brussels, Belgium", "eu")))

    def test_false_positives_are_not_people(self):
        bad = ["Monday Night", "New York", "Black Friday", "United States", "Police Department", "Friday Morning",
               "December Storm", "Wall Street", "General Manager", "Health Ministry", "Los Angeles", "Saint Louis"]
        for b in bad:
            tg = names(W.build(f"{b} said Tuesday that the situation is developing", f"{b} told reporters", "other", "Paris, France", "eu"))
            self.assertNotIn(re.sub(r"\W", "", b), tg, (b, tg))
            self.assertFalse([t for t in tg if t in ("MondayNight", "FridayMorning", "DecemberStorm", "GeneralManager", "HealthMinistry")], (b, tg))

    def test_private_individuals_are_not_tagged(self):
        tg = names(W.build("John Smith, 34, arrested after shooting at Sanford gas station", "Smith was charged on Tuesday", "crime", "Sanford, FL, USA", "na"))
        self.assertNotIn("JohnSmith", tg)

    def test_outlets_are_not_companies_or_people(self):
        tg = names(W.build("Reuters: CNN and BBC report new storm", "", "weather", "Miami, FL, USA", "na"))
        for o in ("Reuters", "CNN", "BBC"):
            self.assertNotIn(o, tg)

class Companies(unittest.TestCase):
    def test_orgs(self):
        tg = names(W.build("NASA and SpaceX delay launch as Pentagon watches", "", "space", "Florida, USA", "na"))
        self.assertTrue({"NASA", "SpaceX"} <= set(tg) or {"NASA", "Pentagon"} <= set(tg), tg)
        self.assertIn("NATO", names(W.build("NATO holds emergency talks", "", "conflict", "Brussels, Belgium", "eu")))
        self.assertIn("FBI", names(W.build("FBI investigates blast", "", "crime", "Austin, TX, USA", "na")))
        self.assertIn("OpenAI", names(W.build("OpenAI releases new model", "", "other", "", "gl")))

    def test_ambiguous_words_need_context(self):
        for title in ("An apple a day keeps the doctor away", "Who is leaving the meta discussion", "Delta flights resume after storm"):
            tg = names(W.build(title, "", "other", "Paris, France", "eu"))
            for bad in ("Apple", "Meta", "WHO", "DeltaAirLines"):
                self.assertNotIn(bad, tg, (title, tg))

    def test_suffix_company(self):
        self.assertIn("Acme", names(W.build("Hackers breach Acme Corp", "", "cyber", "", "gl")))

class FalsePositiveRegressions(unittest.TestCase):
    def test_breach_of_airspace_is_not_a_data_breach(self):
        tg = names(W.build("Over 30 Ukrainian drones breached Estonia's airspace in 2026", "", "conflict", "Estonia", "eu"))
        self.assertNotIn("DataBreach", tg)
        tg = names(W.build("Hospital confirms data breach exposing patient records", "", "cyber", "Dallas, TX, USA", "na"))
        self.assertIn("DataBreach", tg)

    def test_more_public_figures(self):
        tg = names(W.build("Azerbaijan's Aliev gifts Trump portrait carpet", "", "politics", "Washington, DC, USA", "na"))
        self.assertIn("IlhamAliyev", tg); self.assertIn("DonaldTrump", tg)
        self.assertIn("ChristineLagarde", names(W.build("Christine Lagarde: why financial literacy matters", "", "markets", "", "eu")))

class Format(unittest.TestCase):
    def test_clean_distinct_hashtags(self):
        for s in SAMPLES + [("Hello: wörld — 100% #breaking https://x.co/a?b=1 @user", "see https://t.co/zzz", "crime", "L’Escalier, Mauritius", "af")]:
            tg = W.build(*s)
            self.assertTrue(all(re.fullmatch(r"#[A-Za-z][A-Za-z0-9]{1,29}", t) for t in tg), (s, tg))
            self.assertEqual(len({t.lower() for t in tg}), len(tg), tg)
            self.assertFalse([t for t in tg if "http" in t.lower() or "@" in t])

    def test_deterministic(self):
        for s in SAMPLES:
            self.assertEqual(W.build(*s), W.build(*s))

    def test_fast(self):
        t = time.time()
        for _ in range(300):
            for s in SAMPLES:
                W.build(*s)
        self.assertLess((time.time() - t) / (300 * len(SAMPLES)) * 1000, 3.0)   # ms per story

class Items(unittest.TestCase):
    def item(self, **kw):
        d = {"id": "h-abc123", "h": "Man shot at Sanford gas station", "s": "", "d": "", "k": "crime", "loc": "Sanford, FL, USA", "g": "na", "a": 0,
             "xu": "https://x.com/intent/post?text=x&url=y&hashtags=Old,Tags,Only,Five,Here"}
        d.update(kw); return d

    def test_attach_sets_tg_and_rewrites_xu(self):
        it = W.attach(self.item())
        self.assertGreaterEqual(len(it["tg"]), 5)
        self.assertIn("hashtags=Sanford,Florida,USA,Crime", it["xu"])
        self.assertNotIn("Old,Tags", it["xu"])
        x = re.search(r"text=([^&]*)&", it["xu"]).group(1)
        self.assertLessEqual(len(x), 600)

    def test_archive_rows_get_tags_and_keep_empty_xu(self):
        it = W.attach(self.item(a=1, xu="", tg=["#Earthquake", "#Albania", "#USGS"], k="quake", h="M6.4 earthquake in Mamurras, Albania", loc="Mamurras, Albania"))
        self.assertGreaterEqual(len(it["tg"]), 5)
        self.assertEqual(it["tg"][:3], ["#Mamurras", "#Albania", "#Earthquake"])
        self.assertEqual(it["xu"], "")

    def test_idempotent_and_keeps_existing_good_tags(self):
        it = W.attach(self.item())
        first = list(it["tg"]); xu = it["xu"]
        W.attach(it)
        self.assertEqual(first, it["tg"]); self.assertEqual(xu, it["xu"])

    def test_long_headline_and_tags_fit_280(self):
        it = W.attach(self.item(h="A very long headline " * 30))
        from urllib.parse import urlparse, parse_qs
        q = parse_qs(urlparse(it["xu"]).query)
        tags = q["hashtags"][0].split(",")
        self.assertLessEqual(len(q["text"][0]) + 24 + sum(len(t) + 2 for t in tags), 280)
        self.assertGreaterEqual(len(tags), 5)

    def test_attach_all_and_bad_items(self):
        items = [self.item(), {"id": "x"}, {}, self.item(h=None, loc=None, k=None)]
        W.attach_all(items)
        for it in items:
            self.assertGreaterEqual(len(it["tg"]), 5)

class WireTimelineIntegration(unittest.TestCase):
    def test_item_serializer_always_attaches(self):
        import wire_timeline as WT
        d = {"id": "h-1", "h": "Quake near Tokyo", "s": "", "d": "", "k": "quake", "loc": "Tokyo, Japan", "g": "as", "a": 0, "xu": ""}
        WT._tag_item(d)
        self.assertEqual(d["tg"][:3], ["#Tokyo", "#Japan", "#Earthquake"])
        out = WT._tag_out({"items": [{"id": "a", "h": "x", "k": "crime", "a": 1}, {"id": "b", "h": "y", "k": "other", "loc": "Not listed"}]})
        for it in out["items"]:
            self.assertGreaterEqual(len(it["tg"]), 5)
        self.assertEqual(out["items"][1]["tg"][0], "#Global")

    def test_hub_xu_uses_the_same_tags(self):
        import wire_timeline as WT
        xu = WT._hub_xu("h-9", "Strong quake hits Tokyo", "", "quake", "Tokyo, Japan")
        self.assertIn("hashtags=Tokyo,Japan,Earthquake", xu)

if __name__ == "__main__":
    unittest.main()
