"""City + full state/province + country + all discussed locations (Matt t340u-t342u, Dec 2 2026).

The live @BLKOUTNTW NWS post for Pueblo, CO shipped #Pueblo #Monument #USA and dropped #Colorado
because (1) 2-letter abbreviations were not expanded on every poster path, (2) a warning-zone
location label with digits short-circuited the title/body scan, and (3) generic / extra place
tags could crowd the state out of the 3-tag location cap. These tests lock the fix.
"""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import location_tags as LT
import x_tag_guard as XG
import wire_tags as W
import wire_x_poster as WX
import eq_x_poster as E
import ufo_x_poster as U

PUEBLO_TEXT = ("The National Weather Service in Pueblo, CO issued a winter storm warning for "
               "Northern El Paso County/Monument Ridge/Rampart Range Below 7500 Ft, USA.")
PUEBLO_ZONE = "Northern El Paso County/Monument Ridge/Rampart Range Below 7500 Ft, USA"


def low(xs):
    return {x.lstrip("#").lower() for x in xs}


class PuebloColoradoRegression(unittest.TestCase):
    """The exact NWS copy Matt caught on X: #Colorado must always be present."""

    def test_extract_from_copy_alone(self):
        tags = LT.extract("", PUEBLO_TEXT, "")
        # Office city (Pueblo) is not the warned area; the office state still supplies #Colorado.
        for want in ("Colorado", "USA"):
            self.assertIn(want, tags, tags)
        self.assertNotIn("Pueblo", tags)
        self.assertNotIn("CO", tags)
        self.assertIn("ElPasoCounty", tags)
        self.assertTrue("MonumentRidge" in tags or "Monument" in tags, tags)

    def test_extract_from_zone_label_plus_copy(self):
        tags = LT.extract(PUEBLO_ZONE, PUEBLO_TEXT, "")
        self.assertIn("Colorado", tags, tags)
        self.assertIn("USA", tags, tags)
        self.assertNotIn("Pueblo", tags)
        self.assertIn("ElPasoCounty", tags)
        self.assertIn("MonumentRidge", tags)

    def test_wire_build_with_zone_label_still_has_colorado(self):
        tg = W.build(PUEBLO_TEXT, "", "weather", PUEBLO_ZONE, "na")
        self.assertIn("#Colorado", tg); self.assertIn("#USA", tg)
        self.assertNotIn("#Pueblo", tg)
        self.assertGreaterEqual(len(tg), 5); self.assertLessEqual(len(tg), 7)
        self.assertNotIn("#Latest", tg); self.assertNotIn("#Listed", tg)
        self.assertNotIn("#CO", tg)

    def test_wire_x_injects_colorado_when_stale_tags_dropped_it(self):
        it = {"h": PUEBLO_TEXT, "s": PUEBLO_TEXT, "d": "", "k": "weather", "loc": PUEBLO_ZONE, "g": "na",
              "tg": ["#Pueblo", "#Monument", "#USA", "#SevereWeather", "#NWS", "#WeatherAlert"]}
        tg = WX.hashtags(it)
        self.assertIn("#Colorado", tg, tg)
        self.assertIn("#USA", tg, tg)
        self.assertNotIn("#Pueblo", tg)
        self.assertIn("#ElPasoCounty", tg)
        self.assertTrue(5 <= len(tg) <= 7, tg)
        for t in tg:
            self.assertTrue(XG.ok_tag(t.lstrip("#")) or XG.ok_place_tag(t.lstrip("#")), t)

    def test_ensure_never_emits_two_letter_state_code(self):
        tg = LT.ensure_location_tags(["#Pueblo", "#CO", "#USA", "#News", "#Alert"], "Pueblo, CO", PUEBLO_TEXT, "")
        self.assertIn("#Colorado", tg)
        self.assertNotIn("#CO", tg)


class AbbreviationsAndCountries(unittest.TestCase):
    def test_all_fifty_states_and_dc_and_territories_expand(self):
        # a representative city + every 2-letter code in a comma context
        for code, tag in LT.US_STATES.items():
            loc = "Springfield, %s" % code
            # DC / territories have their own implied country still USA
            got = LT.extract(loc, "", "")
            self.assertIn(tag, got, (code, tag, got))
            self.assertIn("USA", got, (code, got))
            self.assertNotIn(code, got) if code not in {"DC"} else True

    def test_canadian_provinces(self):
        cases = {"ON": "Ontario", "BC": "BritishColumbia", "MB": "Manitoba", "AB": "Alberta",
                 "QC": "Quebec", "NS": "NovaScotia", "NB": "NewBrunswick", "SK": "Saskatchewan",
                 "PE": "PrinceEdwardIsland", "NL": "Newfoundland", "NT": "NWT", "NU": "Nunavut", "YT": "Yukon"}
        for code, tag in cases.items():
            got = LT.extract("Townsville, %s" % code, "", "")
            self.assertIn(tag, got, (code, got))
            self.assertIn("Canada", got, (code, got))
            self.assertNotIn(code, got)

    def test_full_state_names_and_country_aliases(self):
        self.assertEqual(LT.extract("", "Wildfire forces evacuations across California", "")[:2], ["California", "USA"])
        self.assertIn("USA", LT.extract("", "A storm in the United States", ""))
        self.assertIn("USA", LT.extract("", "The U.S. issued an alert", ""))
        self.assertIn("UK", LT.extract("United Kingdom", "Floods hit parts of Britain", ""))

    def test_us_city_state_without_country_implies_usa(self):
        self.assertEqual(LT.extract("", "A fire in Dayton, OH burned overnight", "")[:3], ["Dayton", "Ohio", "USA"])
        self.assertEqual(LT.extract("Fairbanks, AK", "", "")[:3], ["Fairbanks", "Alaska", "USA"])

    def test_international_city_country(self):
        self.assertEqual(LT.extract("Paris, France", "Protests in Paris, France", "")[:2], ["Paris", "France"])
        self.assertEqual(LT.extract("", "Strong earthquake shakes Tokyo", "")[:2], ["Tokyo", "Japan"])
        self.assertEqual(LT.extract("15 km WSW of Mamurras, Albania", "", "")[:2], ["Mamurras", "Albania"])

    def test_two_cities_in_different_states(self):
        tags = LT.extract("", "Storms hit Denver, CO and Austin, TX on Tuesday", "")
        self.assertIn("Denver", tags); self.assertIn("Colorado", tags)
        self.assertIn("Austin", tags); self.assertIn("Texas", tags)
        self.assertIn("USA", tags)
        # city, state, country lead; the other city/state follow
        self.assertEqual(tags[:3], ["Denver", "Colorado", "USA"])

    def test_ufo_and_eq_posters_expand_abbreviations(self):
        self.assertEqual(U.location_hashtags("Pueblo, CO")[:3], ["Pueblo", "Colorado", "USA"])
        self.assertEqual(U.location_hashtags("Lancaster, PA, USA")[:3], ["Lancaster", "Pennsylvania", "USA"])
        self.assertEqual(E.place_hashtags("22 km SE of Tonopah, NV"), ["Tonopah", "Nevada", "USA"])
        self.assertEqual(E.place_hashtags("33 km WSW of Nanwalek, Alaska"), ["Nanwalek", "Alaska", "USA"])
        self.assertEqual(E.place_hashtags("Off West Coast of Sumatra, Indonesia"), ["Sumatra", "Indonesia"])


class FalsePositiveGuards(unittest.TestCase):
    def test_common_english_words_are_not_states(self):
        text = ("Come in or meet me here, hi ok oh la de pa ma mo id al went home. "
                "It is ok if he or she can come in with me. "
                "Tell us about the report, or maybe not.")
        self.assertEqual(LT.extract("", text, "please check in with me or him"), [])

    def test_uppercase_conjunctions_without_city_comma_context_do_not_match(self):
        # bare OR / IN / ME / HI in running text, no "City, XX" pattern
        tags = LT.extract("", "WARNING OR ADVISORY remains in effect. ME too. HI there.", "IN theory this is fine.")
        for bad in ("Oregon", "Indiana", "Maine", "Hawaii"):
            self.assertNotIn(bad, tags, tags)

    def test_real_ambiguous_abbreviations_still_match_with_comma_or_in_city(self):
        self.assertEqual(LT.extract("", "Flooding in Portland, OR forced closures", "")[:3], ["Portland", "Oregon", "USA"])
        self.assertIn("Indiana", LT.extract("", "A derailment in Indianapolis, IN closed the line", ""))
        self.assertIn("Maine", LT.extract("", "Storms reach Portland, ME overnight", ""))
        self.assertIn("Louisiana", LT.extract("New Orleans, LA, USA", "", ""))

    def test_kansas_city_is_not_the_state_of_kansas(self):
        # Live @BLKOUTNTW post tagged #Kansas only because "Kansas City" contains the word Kansas.
        for lab, title in (
            ("Kansas City, MO, USA", "Fast blue lights streak across Kansas City sky in tight formation."),
            ("Kansas City, Missouri, USA", "Lights over Kansas City, Missouri"),
            ("", "Fast blue lights streak across Kansas City sky in tight formation."),
        ):
            tags = LT.extract(lab, title, "")
            self.assertIn("KansasCity", tags, tags)
            self.assertIn("Missouri", tags, tags)
            self.assertIn("USA", tags, tags)
            self.assertNotIn("Kansas", tags, tags)
        # The state tag is kept when the story actually names Kansas the state.
        ks = LT.extract("Kansas City, KS, USA", "Lights over Kansas City, Kansas", "")
        self.assertEqual(ks[:3], ["KansasCity", "Kansas", "USA"], ks)
        self.assertNotIn("Missouri", ks, ks)
        self.assertIn("Kansas", LT.extract("", "A tornado warning in Kansas", ""))
        # Same class of false positive: "<State> City" in a different state
        mic = LT.extract("Michigan City, IN, USA", "Storm hits Michigan City, Indiana", "")
        self.assertIn("MichiganCity", mic); self.assertIn("Indiana", mic); self.assertNotIn("Michigan", mic)
        nvc = LT.extract("Nevada City, CA, USA", "Fire near Nevada City, California", "")
        self.assertIn("NevadaCity", nvc); self.assertIn("California", nvc); self.assertNotIn("Nevada", nvc)


class GuardAndBudget(unittest.TestCase):
    def test_zone_slugs_still_rejected_but_place_compounds_allowed(self):
        for t in ("WesternUSArcticOffshore", "NationalWeatherService", "CoastalUnitedStates"):
            self.assertFalse(XG.ok_tag(t), t)
        for t in ("NorthCarolina", "WestVirginia", "WashingtonDC", "BritishColumbia",
                  "ElPasoCounty", "MonumentRidge", "RampartRange", "PrinceEdwardIsland"):
            self.assertTrue(XG.ok_tag(t), t)
            self.assertLessEqual(len(t), 18, t)
        self.assertFalse(XG.ok_tag("DistrictOfColumbia"))   # 19 chars; canonical tag is #DC
        self.assertTrue(XG.ok_tag("DC"))

    def test_ensure_puts_city_state_country_first_and_keeps_finance_tokens(self):
        tg = LT.ensure_location_tags(
            ["#Bitcoin", "$BTC", "#Crypto", "#CryptoNews", "#Pueblo", "#USA", "#News"],
            "Pueblo, CO", PUEBLO_TEXT, "", keep=4, max_hashtags=7)
        self.assertEqual(tg[:4], ["#Bitcoin", "$BTC", "#Crypto", "#CryptoNews"])
        self.assertEqual(tg[4:7], ["#Pueblo", "#Colorado", "#USA"])
        self.assertEqual(sum(1 for t in tg if t.startswith("$")), 1)
        self.assertLessEqual(sum(1 for t in tg if t.startswith("#")), 7)

    def test_generic_fillers_never_crowd_out_core_locations(self):
        tg = LT.ensure_location_tags(
            ["#News", "#Alert", "#Headlines", "#WorldNews", "#BreakingNews"],
            "Pueblo, CO", PUEBLO_TEXT, "")
        # core locations lead; fillers may remain only if there is room
        self.assertEqual(tg[:3], ["#Pueblo", "#Colorado", "#USA"])
        self.assertLessEqual(len([t for t in tg if t.startswith("#")]), 7)

    def test_no_latest_or_listed(self):
        tg = LT.ensure_location_tags(["#Latest", "#Listed", "#Pueblo", "#News", "#Alert"], "Pueblo, CO", PUEBLO_TEXT, "")
        self.assertNotIn("#Latest", tg); self.assertNotIn("#Listed", tg)
        self.assertIn("#Colorado", tg)


class WireAndPosters(unittest.TestCase):
    def test_fairbanks_rebuild_still_recovers_alaska_and_arctic(self):
        it = {"k": "weather", "loc": "Western US Arctic Offshore, Alaska, USA",
              "h": "Heavy Freezing Spray Warning issued for Western US Arctic Offshore",
              "s": "The National Weather Service in Fairbanks AK issued a Heavy Freezing Spray Warning",
              "tg": ["#WesternUSArcticOffshore", "#SevereWeather", "#NWS", "#WeatherAlert",
                     "#Weather", "#NationalWeatherService", "#StormWatch"]}
        tg = WX.hashtags(it)
        for want in ("#Alaska", "#Arctic"):
            self.assertIn(want, tg, tg)
        self.assertNotIn("#Fairbanks", tg)
        self.assertNotIn("#WesternUSArcticOffshore", tg)
        self.assertNotIn("#NationalWeatherService", tg)
        self.assertIn("#USA", tg)
        self.assertTrue(5 <= len(tg) <= 7, tg)

    def test_wire_attach_patches_stale_tags_missing_the_state(self):
        it = {"id": "h-pueblo", "h": PUEBLO_TEXT, "s": "", "d": "", "k": "weather", "loc": "Pueblo, CO", "g": "na", "a": 0,
              "tg": ["#Pueblo", "#USA", "#SevereWeather", "#NWS", "#WeatherAlert"],
              "xu": "https://x.com/intent/post?text=x&url=y&hashtags=Pueblo,USA,SevereWeather,NWS,WeatherAlert"}
        W.attach(it)
        self.assertIn("#Colorado", it["tg"])
        self.assertIn("#Pueblo", it["tg"])
        self.assertGreaterEqual(len(it["tg"]), 5)

    def test_ufo_post_carries_full_state(self):
        t = U.build_text("Glowing orb hovers over Lancaster", "Lancaster, PA, USA")
        self.assertIn("#Lancaster", t); self.assertIn("#Pennsylvania", t); self.assertIn("#USA", t)
        self.assertNotIn("#PA", t.replace("#Pennsylvania", ""))

    def test_eq_post_nanwalek_still_legal(self):
        ev = {"id": "x", "mag": 5.2, "place": "33 km WSW of Nanwalek, Alaska", "time": 1764641847000,
              "lat": 59.24, "lon": -152.47, "depth_km": 69.7, "felt": 858, "cdi": 4.0, "mmi": None,
              "tsunami": 0, "alert": None, "net": "USGS"}
        t = E.build_text(ev)
        self.assertIn("#Nanwalek", t); self.assertIn("#Alaska", t); self.assertIn("#USA", t)
        self.assertIn("#Earthquake", t)



class NwsOfficeAndCoverage(unittest.TestCase):
    """Matt t458u: tag only the warned cities/counties, never the NWS forecast office."""
    TITLE = "Severe Thunderstorm Warning issued 8:11 PM CST until 9:00 PM CST by NWS Lake Charles LA"
    TITLE_COMMA = "Severe Thunderstorm Warning issued 8:11 PM CST until 9:00 PM CST by NWS Lake Charles, LA"
    LOC = "Jasper, TX; Tyler, TX"
    BODY = ("A severe thunderstorm warning is active for Jasper and Tyler in Texas until 9:00 PM CST. "
            "The alert was issued at 8:11 PM CST and covers both cities through the next hour.")

    def test_semicolon_loc_tags_both_cities_not_the_office(self):
        tags = LT.extract(self.LOC, self.TITLE, self.BODY)
        for want in ("Jasper", "Tyler", "Texas", "USA"):
            self.assertIn(want, tags, tags)
        self.assertNotIn("LakeCharles", tags)
        self.assertNotIn("Louisiana", tags)
        self.assertNotIn("Lake", tags)
        self.assertNotIn("Charles", tags)

    def test_office_with_comma_also_dropped(self):
        tags = LT.extract(self.LOC, self.TITLE_COMMA, "")
        self.assertIn("Tyler", tags, tags)
        self.assertNotIn("LakeCharles", tags)

    def test_word_boundaries_do_not_invent_office_or_split_cities(self):
        # "Lake Charles" must not become #Lake or #Charles; "Kansas" is covered elsewhere.
        tags = LT.extract(self.LOC, self.TITLE, self.BODY)
        self.assertTrue(all(t.lower() not in {"lake", "charles"} for t in tags), tags)

    def test_and_cities_in_state_from_copy_when_loc_missing(self):
        tags = LT.extract("", "", "A severe thunderstorm warning is active for Jasper and Tyler in Texas until 9:00 PM CST.")
        self.assertIn("Jasper", tags, tags)
        self.assertIn("Tyler", tags, tags)
        self.assertIn("Texas", tags, tags)
        self.assertIn("USA", tags, tags)

    def test_wire_x_hashtags_keep_tyler_drop_lake_charles(self):
        it = {"h": self.TITLE, "s": self.BODY, "d": "", "k": "hazard", "loc": self.LOC, "g": "na",
              "tg": ["#Jasper", "#Texas", "#USA", "#LakeCharles", "#SevereWeather", "#NWS", "#WeatherAlert"]}
        tg = WX.hashtags(it)
        for want in ("#Jasper", "#Tyler", "#Texas", "#USA"):
            self.assertIn(want, tg, tg)
        self.assertNotIn("#LakeCharles", tg)
        self.assertTrue(5 <= len(tg) <= 7, tg)


    def test_trailing_usa_office_state_is_not_tagged(self):
        # Live Wire title: office state AL after USA, coverage is Mississippi.
        title = "Tornado Warning for 3 counties in Southeast Mississippi, USA, AL until 10:00PM CST"
        tags = LT.extract("3 counties in Southeast Mississippi, USA", title, "")
        self.assertIn("Mississippi", tags, tags)
        self.assertIn("USA", tags, tags)
        self.assertNotIn("Alabama", tags, tags)
        self.assertNotIn("Mobile", tags, tags)
        # Stale stored tags from the office must be dropped too.
        tg = WX.hashtags({"h": title, "s": "", "d": "", "k": "weather",
                          "loc": "3 counties in Southeast Mississippi, USA",
                          "tg": ["#Mobile", "#Alabama", "#USA", "#SevereWeather", "#Tornado", "#NWS", "#WeatherAlert"]})
        self.assertIn("#Mississippi", tg, tg)
        self.assertNotIn("#Alabama", tg, tg)
        self.assertNotIn("#Mobile", tg, tg)
        # When the trailing code is the coverage state, keep it (Alaska).
        ak = LT.extract("Haines Borough and Klukwan, USA",
                        "Winter Storm Watch for Haines Borough and Klukwan, USA, AK through Dec 6", "")
        self.assertIn("Alaska", ak, ak)
        self.assertIn("USA", ak, ak)

    def test_coverage_label_pueblo_is_kept_when_the_city_is_the_place(self):
        # When the loc itself is Pueblo, CO, the city is the story place, not only the office.
        tags = LT.extract("Pueblo, CO", "Winter storm hits Pueblo, CO", "")
        self.assertEqual(tags[:3], ["Pueblo", "Colorado", "USA"], tags)


if __name__ == "__main__":
    unittest.main()
