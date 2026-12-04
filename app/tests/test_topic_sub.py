"""Subcategory share art (Matt pt424u, Dec 4 2026): a flood never gets fire art, a fire never gets snow or flood art."""
import base64, io, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import topic_sub as T
import topic_og as O

FIRE = ["Brush fire forces evacuations near Ojai", "Red Flag Warning issued for Los Angeles County", "Wildfire grows to 12,000 acres",
        "Green forest fire notification in Chad", "Fire Weather Watch issued November 30 by NWS Tiyan GU", "Bushfire emergency in Victoria"]
FLOOD = ["Flash Flood Warning issued December 3 by NWS Shreveport LA", "Flood Watch issued November 29 by NWS San Diego CA",
         "Green flood alert in Indonesia", "Torrential rain floods streets in Valencia", "River overflows its banks in Bavaria"]
SNOW = ["Winter Storm Warning issued December 3 by NWS Juneau AK", "Blizzard closes I-80 in Wyoming", "Freeze Warning for central Florida",
        "Heavy snow expected across the Upper Midwest", "Ice storm leaves 40,000 without power"]
MIXED = ["Burn scar flash flooding after wildfire", "Snow ends fire season in the Sierra", "Heat wave follows the floods"]


class Classify(unittest.TestCase):
    def test_fire(self):
        for t in FIRE:
            self.assertEqual(T.classify("weather", t), "wildfire", t)

    def test_flood(self):
        for t in FLOOD:
            self.assertEqual(T.classify("weather", t), "flood", t)

    def test_snow(self):
        for t in SNOW:
            self.assertEqual(T.classify("weather", t), "winter", t)

    def test_never_cross_hazard(self):
        for t in FIRE:
            self.assertNotIn(T.classify("weather", t), ("flood", "winter", "tropical"), t)
        for t in FLOOD:
            self.assertNotIn(T.classify("weather", t), ("wildfire", "winter", "heat"), t)
        for t in SNOW:
            self.assertNotIn(T.classify("weather", t), ("wildfire", "flood", "heat"), t)

    def test_mixed_goes_neutral(self):
        for t in MIXED:
            self.assertEqual(T.classify("weather", t), "general", t)

    def test_other_hazards(self):
        self.assertEqual(T.classify("weather", "Tornado Warning issued November 29 by NWS Tallahassee FL"), "tornado")
        self.assertEqual(T.classify("weather", "Typhoon Fung-wong makes landfall"), "tropical")
        self.assertEqual(T.classify("weather", "Atlantic Tropical Weather Outlook"), "tropical")
        self.assertEqual(T.classify("weather", "Severe Thunderstorm Warning issued November 29"), "storm")
        self.assertEqual(T.classify("weather", "Excessive Heat Warning for Phoenix"), "heat")
        self.assertEqual(T.classify("weather", "Ayancik landslide prompts evacuation"), "landslide")
        self.assertEqual(T.classify("weather", "Dense Fog Advisory"), "dustfog")
        self.assertEqual(T.classify("weather", "Gale Watch for coastal waters off Maine, USA, ME through Dec 6"), "wind")
        self.assertEqual(T.classify("weather", "High Wind Warning issued November 29 by NWS Morristown TN"), "wind")
        self.assertEqual(T.classify("weather", "Storm Warning issued November 29 by NWS Medford OR"), "wind")
        self.assertEqual(T.classify("weather", "Winter Storm Warning issued December 3 by NWS Juneau AK"), "winter")
        self.assertEqual(T.classify("weather", "Tropical Storm Warning for the Florida Keys"), "tropical")

    def test_sport_and_politics_never_get_hazard_art(self):
        for t in ["Hurricanes Coach Outlines Development Goals for Defenseman", "Golden Hurricane snaps losing streak with win over IU Indy",
                  "Victorian Labor swept from power in landslide defeat", "Rugby 7s: Drought at home inspires Fiji to win in Dubai"]:
            self.assertEqual(T.classify("weather", t), "general", t)

    def test_crime_subcategories(self):
        cases = {"homicide": ["Man charged with murder after body found in Ohio home", "Woman found dead in Atlanta apartment"],
                 "shooting": ["Two wounded in mass shooting at Houston nightclub", "Police shoot suspect after traffic stop"],
                 "assault": ["Woman stabbed on subway platform in Brooklyn", "Man arrested for carjacking in Detroit"],
                 "robbery": ["Jewelry store robbed in smash-and-grab heist", "Burglars break into Denver pharmacy"],
                 "missing": ["Amber Alert issued for missing 7-year-old", "Search for hiker last seen Tuesday"],
                 "arson": ["Arson suspect arrested after church set on fire", "Molotov cocktail thrown at office"],
                 "drugs": ["Coast Guard seizes 2 tons of cocaine off Florida", "Fentanyl bust nets 40 arrests"],
                 "fraud": ["Former mayor charged with fraud and money laundering", "Ponzi scheme operator sentenced"],
                 "pursuit": ["Suspect leads police on chase through Dallas", "Standoff ends after barricaded man surrenders"],
                 "general": ["Judge sentences man to 20 years", "Teen arrested after school threat", "Hornets beat Lakers in shootout"]}
        for sub, titles in cases.items():
            for t in titles:
                self.assertEqual(T.classify("crime", t), sub, t)

    def test_crime_arson_never_gets_wildfire_art_and_vice_versa(self):
        self.assertEqual(T.pick("h-1", "crime", "Arson suspect arrested after church set on fire")[0], "arson")
        self.assertTrue(all("/crime/arson/" in f for f in T.files("crime", "arson")))
        self.assertEqual(T.classify("weather", "Wildfire grows to 12,000 acres"), "wildfire")

    def test_quake_and_uap_subcategories(self):
        q = {"tsunami": ["Tsunami warning issued after M7.6 quake off Japan"], "volcano": ["Volcano erupts in Indonesia, ash plume reaches 5 km", "Lava flows threaten village"],
             "damage": ["Earthquake collapses buildings, rescuers search rubble", "Death toll rises after quake"], "quake": ["M5.2 earthquake strikes near Tonga", "Earthquake 4.8 - Southern California"]}
        for sub, titles in q.items():
            for t in titles:
                self.assertEqual(T.classify("quake", t), sub, t)
        u = {"orb": ["Pilots report glowing orb over Ohio"], "craft": ["Triangular craft filmed hovering over Arizona", "Metallic disc videoed near Phoenix"],
             "lights": ["Strange lights seen over Lake Michigan", "Formation of lights spotted in Texas sky"],
             "flir": ["Navy releases FLIR footage of UAP", "Infrared video shows heat signature over the water"],
             "radar": ["Object tracked on radar for 12 minutes", "NORAD reports unexplained radar contact"],
             "ocean": ["USO filmed underwater off California", "Submerged object rises from under the sea"],
             "disclosure": ["Pentagon releases UAP report", "Congress holds UAP hearing"],
             "desert": ["Ranch family reports UAP over New Mexico desert", "Witnesses at a mesa report a UAP"],
             "anomaly": ["Lenticular cloud anomaly filmed over Andes", "Sky distortion reported by astronomers"],
             "general": ["Lufthansa union strike grounds flights", "Alien Metals shares jump 12%", "Alien: Earth season finale beat expectations"]}
        for sub, titles in u.items():
            for t in titles:
                self.assertEqual(T.classify("uap", t), sub, t)

    def test_no_rules_no_sub(self):
        self.assertIsNone(T.classify("conflict", "Missile strike"))
        self.assertIsNone(T.pick("h-1", "conflict", "Missile strike"))


class Files(unittest.TestCase):
    def test_every_card_is_clean_1200x630_jpeg(self):
        from PIL import Image
        cards = T.all_cards()
        self.assertTrue(cards)
        for topic, sub, n in cards:
            self.assertGreaterEqual(n, 3, (topic, sub))
            for v in range(1, n + 1):
                body = T.jpeg(topic, sub, v)
                self.assertTrue(body and body[:2] == b"\xff\xd8", (topic, sub, v))
                self.assertLess(len(body), 400 * 1024)
                im = Image.open(io.BytesIO(body))
                self.assertEqual(im.size, (1200, 630), (topic, sub, v))
                self.assertFalse(im.getexif(), "no EXIF metadata")
                self.assertNotIn(b"Exif", body[:64]); self.assertNotIn(b"<x:xmpmeta", body)

    def test_every_rule_has_art(self):
        for topic, rules in T.RULES.items():
            for sub, _, _ in rules:
                self.assertTrue(T.files(topic, sub), (topic, sub))
            self.assertTrue(T.files(topic, T.GENERIC[topic]))

    def test_router_reads_only_its_folder(self):
        for t in FLOOD:
            hit = T.pick("h-x", "weather", t)
            self.assertEqual(hit[0], "flood")
            self.assertTrue(all("/weather/flood/" in f for f in T.files("weather", "flood")))

    def test_stable_and_rotating(self):
        a = T.pick("h-aaa", "weather", FLOOD[0]); self.assertEqual(a, T.pick("h-aaa", "weather", FLOOD[0]))
        seen = {T.pick(f"h-{i}", "weather", FLOOD[0])[1] for i in range(40)}
        self.assertGreater(len(seen), 1)


class Serve(unittest.TestCase):
    def test_story_url_and_route(self):
        u = O.story_image_url("h-abc", "weather", "Flash Flood Warning issued for Harris County")
        self.assertRegex(u, r"^https://blackout\.network/og/topic/weather/flood/\d{2}\.jpg\?v=")
        self.assertNotIn("share-logo", u)
        code, body, ct = O.handle_get(u.split("blackout.network", 1)[1])
        self.assertEqual((code, ct), (200, "image/jpeg"))
        self.assertEqual(O.handle_get("/og/topic/weather/flood/99.jpg")[0], 404)
        self.assertEqual(O.handle_get("/og/topic/weather/nosuch/01.jpg")[0], 404)

    def test_kill_switch(self):
        os.environ["BN_OG_SUB"] = "0"
        try:
            u = O.story_image_url("h-abc", "weather", "Flash Flood Warning")
            self.assertRegex(u, r"/og/topic/weather/\d{2}\.jpg")
        finally:
            os.environ.pop("BN_OG_SUB", None)

    def test_x_poster_uses_sub_art(self):
        import tempfile, wire_x_poster as W
        d = tempfile.mkdtemp()
        p = W.sub_card_path({"id": "h-1", "k": "weather", "h": "Blizzard Warning for Denver"}, d)
        self.assertIn("wire-x-sub-weather-winter-", p)
        self.assertIsNone(W.sub_card_path({"id": "h-1", "k": "conflict", "h": "Missile strike"}, d))


if __name__ == "__main__":
    unittest.main()
