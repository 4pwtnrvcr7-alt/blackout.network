"""hub_place: city/state/country for cloud-hub Wire stories, "Not listed" when unknown, context-clue disambiguation,
misspellings, and the 5-tag Post on X set (Matt pt94u, t95u-t102u). Offline only."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hub_place as HP

L = lambda title, src="", summary="", loc="": HP.locate(title, summary, loc, src)["label"]

class Headlines(unittest.TestCase):
    CASES = [
        ("Delhi Metro passenger caught between closing train doors suffers injuries to both shoulders", "Times of India", "Delhi, India"),
        ("IMPD: Person critically injured in shooting on east side of Indianapolis", "WTHR", "Indianapolis, IN, USA"),
        ("False tsunami alarm causes panic for WA coastal communities", "KIRO 7", "Washington State, USA"),
        ("Suspect arrested in Tacoma, WA homicide investigation", "FOX 13 Seattle", "Tacoma, WA, USA"),
        ("Son accused of severing father's fingertip during violent Ventura County attack", "KTLA", "Ventura County, CA, USA"),
        ("Four injured in Lancaster County crash involving Amazon vehicle", "WGAL", "Lancaster County, PA, USA"),
        ("Relatives of 3 people killed in Pike County shooting speak out for first time", "WSFA", "Pike County, AL, USA"),
        ("Cedar Hill family loses longtime home in holiday fire", "KSDK", "Cedar Hill, MO, USA"),
        ("1 dead, another hurt in 'intentional crash and shooting' in Woodstock, police say", "11Alive", "Woodstock, GA, USA"),
        ("Family of 15-year-old killed in Columbia pedestrian crash calls for road safety improvements", "WLTX", "Columbia, SC, USA"),
        ("Man clocking over 80mph in a 45mph zone causes crash in Warrenton", "WUSA9", "Warrenton, VA, USA"),
        ("Suspect wanted for murder in Las Vegas, Nevada, arrested in Tucumcari", "KOAT", "Las Vegas, NV, USA"),
        ("Language school student arrested after woman pushed to death at station in Tokyo", "The Japan Times", "Tokyo, Japan"),
        ("Sydney couple's costly home renovation ends with A$876,000 compensation", "Times of India", "Sydney, New South Wales, Australia"),
        ("NCB busts clandestine synthetic drug lab in Srinagar, four arrested", "Times of India", "Srinagar, Jammu and Kashmir, India"),
        ("Heavy suppressions after Auckland man charged with grooming, abusing teen girl", "NZ Herald", "Auckland, New Zealand"),
        ("Man found guilty of assaulting female hiker in Victoria", "ABC Australia", "Victoria, Australia"),
        ("Investigators work to determine cause of southwest Houston apartment fire", "KHOU", "Houston, TX, USA"),
        ("Dallas man arrested for murder at Thanksgiving party", "FOX 4 Dallas", "Dallas, TX, USA"),
        ("EXCLUSIVE: Saint Cloud couple delivered baby in car", "FOX 35 Orlando", "Saint Cloud, FL, USA"),
        ("Amber Alert issued for missing Florida 13-year-old", "WFLA", "Florida, USA"),
        ("Iowa nurse recalls time before measles vaccination", "KCCI", "Iowa, USA"),
        ("Houthis attack Saudi gas station as fighting in Yemen displaces 370,000", "Al Jazeera", "Yemen"),
        ("Recent attacks in Strait of Hormuz threaten a return to all-out war", "ABC Australia", "Strait of Hormuz"),
        ("Westport to get $45m of flood protection to withstand a one-in-67-year flood", "RNZ", "Westport, West Coast, New Zealand"),
        ("Arrest warrant sought for test-taker over alleged college exam cheating", "Yonhap", "South Korea"),
        ("Stolen car leads to hidden electronics, bank cards and three arrests", "Stuff", "New Zealand"),
        ("Crews battle grass fire", "KIRO 7", "Seattle, WA, USA"),
        ("Two hurt in crash", "WGAL", "Lancaster, PA, USA"),
        ("Bushfire threatens homes", "rfs.nsw.gov.au", "New South Wales, Australia"),
    ]
    def test_headlines(self):
        bad = [(t, L(t, s), want) for t, s, want in self.CASES if L(t, s) != want]
        self.assertEqual(bad, [])

    def test_feed_places(self):
        self.assertEqual(L("M 3.9 - Tarapaca, Chile", "earthquake.usgs.gov", loc="Tarapaca, Chile"), "Tarapaca, Chile")
        self.assertEqual(L("M 5.1 - South Sandwich Islands region", "earthquake.usgs.gov", loc="South Sandwich Islands region"), "South Sandwich Islands region")
        self.assertEqual(L("M 2.6 - 10 km NE of Aguanga, CA", "earthquake.usgs.gov", loc="10 km NE of Aguanga, CA"), "10 km NE of Aguanga, CA, USA")
        self.assertEqual(L("Seattle Fire Department responds to fire", "Seattle Fire Department", loc="Pike St, Seattle, Washington"), "Pike St, Seattle, WA, USA")
        self.assertTrue(L("Flood warning: River Avon (England)", "environment.data.gov.uk", loc="River Avon at Bath, England").endswith("England, United Kingdom"))

    def test_not_listed_never_global(self):
        g = HP.locate("Man charged after stabbing at party", "", "", "Al Jazeera")
        self.assertIsNone(g["label"])
        self.assertEqual(HP.display(g["label"], "Man charged after stabbing at party"), "Not listed")
        self.assertEqual(HP.display(None, "Measles cases rise worldwide, WHO says"), "Global")
        self.assertEqual(HP.display("Delhi, India", "x"), "Delhi, India")

class ContextClues(unittest.TestCase):
    def test_la(self):
        self.assertEqual(L("LAPD investigates shooting in LA", "NPR"), "Los Angeles, CA, USA")
        self.assertEqual(L("Brush fire near Hollywood, L.A. residents told to leave", "NPR"), "Los Angeles, CA, USA")
        self.assertEqual(L("Flooding swamps parish roads across LA after storms", "NPR"), "Louisiana, USA")
        self.assertEqual(L("Shooting in Shreveport, LA leaves 2 hurt", "NPR"), "Shreveport, LA, USA")
        self.assertEqual(L("Storm knocks out power across LA", "WAFB"), "Louisiana, USA")
        self.assertEqual(L("Storm knocks out power across LA", "KTLA"), "Los Angeles, CA, USA")

    def test_washington(self):
        self.assertEqual(L("Congress returns to Washington as shutdown looms", "NPR"), "Washington, DC, USA")
        self.assertEqual(L("Washington wildfire forces evacuations near Spokane", "NPR"), "Spokane, WA, USA")
        self.assertEqual(L("Ferry service halted across Puget Sound as storm hits Washington", "NPR"), "Washington State, USA")

    def test_georgia(self):
        self.assertEqual(L("Protests in Georgia as Tbilisi police clash with crowds", "Al Jazeera"), "Tbilisi, Georgia")
        self.assertEqual(L("Georgia election protests as Russia ties questioned", "Al Jazeera"), "Georgia")
        self.assertEqual(L("GBI investigates deadly shooting in Georgia", "NPR"), "Georgia, USA")
        self.assertEqual(L("Tornado warning for Georgia counties near Atlanta", "NPR"), "Atlanta, GA, USA")

    def test_ca(self):
        self.assertEqual(L("Shooting in Fresno, CA leaves one dead", "NPR"), "Fresno, CA, USA")
        self.assertEqual(L("Snowstorm buries Toronto, CA as Ontario braces for more", "BBC News"), "Toronto, Ontario, Canada")

    def test_misspellings(self):
        self.assertEqual(L("Wildfire spreads in Los Angles hills", "NPR"), "Los Angeles, CA, USA")
        self.assertEqual(L("Flooding in Loisianna after levee breach", "NPR"), "Louisiana, USA")
        self.assertEqual(L("Pennslyvania trooper hurt in crash", "NPR"), "Pennsylvania, USA")
        self.assertEqual(L("Massachussets man charged", "NPR"), "Massachusetts, USA")
        self.assertEqual(L("Tennesse storms leave thousands without power", "NPR"), "Tennessee, USA")
        self.assertEqual(L("Mississipi river flood warning", "NPR"), "Mississippi, USA")
        self.assertEqual(L("Floridia deputies search for suspect", "NPR"), "Florida, USA")
        self.assertEqual(L("Californina quake rattles homes", "NPR"), "California, USA")
        self.assertEqual(L("Drone strike hits Kiev apartment block", "Al Jazeera"), "Kyiv, Ukraine")

    def test_two_letter_codes_need_comma(self):
        for t in ("Man held IN connection with robbery", "Police say OK to return home", "Woman, 34, found dead ME office says",
                  "HI there: scam texts target seniors", "OR else: police warn of scam", "Fire on DE farm road"):
            g = HP.locate(t, "", "", "Al Jazeera")["label"]
            self.assertFalse(g and g.endswith(", USA"), (t, g))

class Tags(unittest.TestCase):
    def test_five_tags_location_topic_specifics(self):
        for t, k, loc in (("IMPD: Person critically injured in shooting on east side of Indianapolis", "crime", "Indianapolis, IN, USA"),
                          ("Delhi Metro passenger caught between closing train doors", "wreck", "Delhi, India"),
                          ("M 3.9 - Tarapaca, Chile", "quake", "Tarapaca, Chile"),
                          ("Ransomware attack hits hospital network", "cyber", ""),
                          ("Unexplained death under investigation", "other", "")):
            tg = HP.hashtags(t, "", k, loc)
            self.assertEqual(len(tg), 5, (t, tg))
            self.assertEqual(len({x.lower() for x in tg}), 5)
            self.assertTrue(all(x.isalnum() for x in tg), tg)
        tg = HP.hashtags("IMPD: Person critically injured in shooting on east side of Indianapolis", "", "crime", "Indianapolis, IN, USA")
        self.assertEqual(tg[:2], ["Indianapolis", "Indiana"]); self.assertIn("Shooting", tg); self.assertIn("Crime", tg)

    def test_country_only_us_story_still_gets_a_location_tag(self):
        tg = HP.hashtags("Suspected human remains found in wanted man's car after alleged drunken road rage crash: police", "", "wreck", "USA")
        self.assertEqual(tg[0], "USA"); self.assertTrue("Rage" in tg or "Crash" in tg, tg); self.assertEqual(len(tg), 5)

    def test_intent_fits_280_keeps_5_tags(self):
        from urllib.parse import urlparse, parse_qs
        tg = HP.hashtags("Shooting in Indianapolis", "", "crime", "Indianapolis, IN, USA")
        u = HP.x_intent("h-0123456789abcd", "A " * 200 + "very long headline", tg)
        q = parse_qs(urlparse(u).query)
        self.assertEqual(len(q["hashtags"][0].split(",")), 5)
        self.assertLessEqual(len(q["text"][0]) + 24 + sum(len(x) + 2 for x in tg), 280)
        self.assertEqual(q["url"][0], "https://blackout.network/wire/h-0123456789abcd?s=x")

    def test_melania_trump_hologram_tree_is_not_publisher_country(self):
        """Matt t108u: h-1d7c0889641157 was tagged #NewZealand from NZ Herald/RNZ/Stuff and padded with
        #Infrastructure #Emergency #PublicSafety. The headline is a White House / Melania Trump story."""
        H = "Melania Trump wows with a hologram Christmas tree, before power cuts out"
        for src in ("NZ Herald", "RNZ", "Stuff", "KIRO 7", "Al Jazeera"):
            g = HP.locate(H, "", "", src)
            self.assertEqual(g["label"], "Washington, DC, USA", src)
            self.assertEqual(g["how"], "cue")
        # a true local NZ story still inherits the outlet country when the text names no place
        self.assertEqual(L("Stolen car leads to hidden electronics, bank cards and three arrests", "Stuff"), "New Zealand")
        # a world-institution story from the same outlet is not New Zealand
        self.assertIsNone(HP.locate("NATO ministers meet as tensions rise", "", "", "Stuff")["label"])
        tg = HP.hashtags(H, "", "infra", "Washington, DC, USA")
        self.assertEqual(len(tg), 5)
        self.assertNotIn("NewZealand", tg)
        for filler in ("Infrastructure", "Emergency", "PublicSafety", "EmergencyAlert", "Community", "LocalNews",
                       "ChristmasTree", "MelaniaTrump", "WashingtonDC", "CriminalCharges", "HealthAlert"):
            self.assertNotIn(filler, tg, tg)
        self.assertIn("Washington", tg)
        self.assertIn("DC", tg)
        self.assertIn("PowerOutage", tg)
        self.assertIn("Melania", tg)
        self.assertIn("Trump", tg)

    def test_five_legal_tags_no_sentence_mashups(self):
        """Matt t119u-t121u: every story gets 5 tags; no 3+ word joins; two-word only if allowlisted."""
        import x_tag_guard as XG
        cases = [
            ("Hackers Exploit Rejetto HFS to Target Check Point Servers as CISA Flags Two Flaws", "cyber", ""),
            ("Melania Trump wows with a hologram Christmas tree, before power cuts out", "infra", "Washington, DC, USA"),
            ("IMPD: Person critically injured in shooting on east side of Indianapolis", "crime", "Indianapolis, IN, USA"),
            ("Ransomware attack hits hospital network", "cyber", ""),
        ]
        for title, k, loc in cases:
            tg = HP.hashtags(title, "", k, loc)
            self.assertEqual(len(tg), 5, (title, tg))
            for tag in tg:
                self.assertTrue(XG.ok_tag(tag), (title, tag, tg))
                self.assertLessEqual(len(tag), 18)
                words = XG.camel_words(tag)
                self.assertLess(len(words), 3, tag)
                if len(words) == 2:
                    self.assertTrue(XG.allowed_compound(tag), tag)
        tg = HP.hashtags("Hackers Exploit Rejetto HFS to Target Check Point Servers as CISA Flags Two Flaws", "", "cyber", "")
        self.assertIn("CISA", tg)
        self.assertNotIn("CheckPoint", tg)
        self.assertTrue(any(x in tg for x in ("Hackers", "Exploit", "Rejetto", "HFS", "Cybersecurity")))

    def test_kremlin_and_downing_street_cues(self):
        self.assertEqual(L("Kremlin issues a new statement after overnight strikes", "Stuff"), "Moscow, Russia")
        self.assertEqual(L("Downing Street rejects the latest briefing", "NZ Herald"), "London, England, United Kingdom")

    def test_war_outranks_crime_zaporizhzhia(self):
        """Matt t127u: Russian forces attack in Zaporizhzhia is War & conflict, never Crime/Assault/TrueCrime."""
        import wire_hub as WH, wire_timeline as WT, x_tag_guard as XG, war_cue as WC
        t = "Russian forces attack residential building in Zaporizhzhia, killing man and injuring two women"
        self.assertTrue(WC.is_war(t))
        self.assertEqual(WH._cat_title(t), "war/conflict")
        self.assertEqual(WH._cat_for(t, "crime"), "war/conflict")
        self.assertEqual(WH._cat_for(t, ""), "war/conflict")
        self.assertEqual(WT.cat_key("crime", t, False), "conflict")
        self.assertEqual(WT.cat_key("", t, False), "conflict")
        self.assertEqual(WT.cat_key("war/conflict", t, False), "conflict")
        loc = HP.locate(t, "", "", "Al Jazeera")
        self.assertIn("Zaporizhzhia", loc["label"], loc)
        self.assertNotIn("Zaporizhzhya", loc["label"], loc)
        # Even if the stored category and gazetteer spelling are wrong, tags must be clean.
        for k, lab in (
            (WT.cat_key(WH._cat_for(t, ""), t, False), loc["label"]),
            ("crime", "Zaporizhzhya, Ukraine"),
        ):
            tg = HP.hashtags(t, "", k, lab)
            self.assertEqual(len(tg), 5, tg)
            low = {x.lower() for x in tg}
            for bad in ("truecrime", "crime", "assault"):
                self.assertNotIn(bad, low, tg)
            self.assertIn("zaporizhzhia", low, tg)
            self.assertNotIn("zaporizhzhya", low, tg)
            self.assertTrue(low & {"ukraine"}, tg)
            self.assertTrue(low & {"russia", "russian"}, tg)
            self.assertTrue(low & {"war", "conflict"}, tg)
            for tag in tg:
                self.assertTrue(XG.ok_tag(tag), (tag, tg))
        # Tone-deaf tags are rejected at the guard, not just this headline.
        self.assertFalse(XG.ok_tag("TrueCrime"))
        self.assertIsNone(XG.normalize_one("TrueCrime"))



if __name__ == "__main__":
    unittest.main()
