"""Matt t396u (Dec 2 2026): hub story h-eea832683b272f ("ICE detains three Mexicans ...") was tagged #Australia #DominicanRepublic #Oceania because
the summary said two of the men "son de Australia y Republica Dominicana" - an origin, not a place - and the row was placed in Australia.
Also: ICE / DHS never implied #USA, and a known-city table turned Birmingham AL into #England, Rome GA into #Italy, Melbourne FL into #Australia."""
import json, os, re, sys, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import location_tags as LT, hub_place as HP, wire_tags as WG, wire_timeline as WT

TITLE = 'ICE detains three Mexicans accused of pedophilia, homicide and drug trafficking: labels them "dangerous illegal immigrants"'
ES = "El Departamento de Seguridad Nacional dio a conocer las detenciones; los otros dos hombres son de Australia y República Dominicana."
EN = "The Department of Homeland Security released the arrests; the other two men are from Australia and the Dominican Republic."
BANNED = {"#Australia", "#DominicanRepublic", "#Oceania"}


def tags_for(title, summ, loc=None, k="crime"):
    loc = HP.locate(title, summ)["label"] if loc is None else loc
    return WG.build(title, summ, k, loc or "", WT.region_key(loc or "", title))


class IceStory(unittest.TestCase):
    def test_locate_not_australia(self):
        for s in (ES, EN):
            lab = HP.locate(TITLE, s)["label"]
            self.assertIsNotNone(lab); self.assertNotIn("Australia", lab); self.assertTrue("USA" in lab, lab)
    def test_tags_exact_story(self):
        for s in (ES, EN):
            t = tags_for(TITLE, s)
            self.assertFalse(BANNED & set(t), t)
            for need in ("#USA", "#Mexico", "#Crime"): self.assertIn(need, t)
            self.assertTrue(5 <= len(t) <= 7)
        self.assertIn("#ICE", tags_for(TITLE, ES))
    def test_even_with_the_stale_australia_label(self):
        t = WG.build(TITLE, ES, "crime", "Australia", "oc")       # a row stored before the fix: Australia is only kept because the label says so
        self.assertNotIn("#DominicanRepublic", t); self.assertIn("#USA", t); self.assertIn("#Mexico", t)
    def test_share_intent_builder_x_share(self):
        import x_share
        item = {"title": TITLE, "headline": TITLE, "location": "Washington, DC, USA", "brief": ES, "category": "crime"}
        tags = x_share.location_tags(item)
        self.assertNotIn("Australia", tags); self.assertNotIn("DominicanRepublic", tags)


class Origin(unittest.TestCase):
    def test_origin_stripped(self):
        self.assertEqual(LT.extract("", "", "They are from Australia and the Dominican Republic."), [])
        self.assertEqual(LT.extract("", "", "Dos hombres son de Australia y República Dominicana."), [])
        self.assertIn("Colorado", LT.extract("", "", "He is from Pueblo, Colorado."))
        self.assertIn("Mexico", LT.extract("", "", "Troops deployed to Mexico, officials said."))
    def test_us_cues(self):
        for s in ("ICE agents detain a man.", "Homeland Security said", "The FBI arrested him", "Seguridad Nacional anunció"):
            self.assertIn("USA", LT.extract("", "", s), s)
        self.assertNotIn("USA", LT.extract("", "", "ICE WARNING for the lake, sheet of ice on road"))


class CityCollisions(unittest.TestCase):
    CASES = [("Birmingham, AL, USA", "Police: 30 rounds fired in Birmingham shooting that killed 2", {"#England", "#UK"}),
             ("Floyd County, GA, USA", "UPDATE: Missing Rome girl found safe, according to police", {"#Italy"}),
             ("Melbourne, FL, USA", "Bodycam shows arrest of former Melbourne Beach police chief", {"#Australia", "#Victoria"}),
             ("Manchester, Jamaica", "M56 traffic RECAP as crash near Manchester Airport sees all lanes held", {"#England", "#UK"})]
    def test_no_wrong_country(self):
        for loc, h, banned in self.CASES:
            t = WG.build(h, "", "crime", loc, WT.region_key(loc, h)); self.assertFalse(banned & set(t), (h, t))
    def test_real_city_still_works(self):
        self.assertIn("#England", WG.build("Fire in Birmingham city centre", "", "hazard", "Birmingham, England, UK", "eu"))
        self.assertIn("#Italy", WG.build("Rome, Italy hosts summit", "", "politics", "", "gl"))
    def test_person_name_jordan(self):
        self.assertNotIn("#MiddleEast", WG.build("Jordan Collins sentenced to 40 years for murder", "", "crime", "Not listed", WT.region_key("Not listed", "Jordan Collins sentenced to 40 years for murder")))
        self.assertEqual(WT.region_key("", "Jordan strikes Syria border"), "me")


class LiveBatch(unittest.TestCase):
    """40+ real live /wire stories (Dec 2 2026): every country tag must be spelled, or implied, by the story itself."""
    def test_no_unsupported_country(self):
        
        with open(os.path.join(HERE, "tests", "fixtures", "live_wire_sample_20261202.json")) as fh: its = json.load(fh)
        self.assertGreaterEqual(len(its), 40)
        ctry = set(LT.COUNTRY.values()) | set(WG._COUNTRY.values())
        for it in its:
            h, s, d, loc = it["h"], it.get("s") or "", it.get("d") or "", it.get("loc") or ""
            tags = WG.build(h, d or s, it.get("k") or "", loc, it.get("g") or "") if it["id"] != "h-eea832683b272f" else tags_for(h, s)
            text = " ".join([h, s, d, loc]); low = text.lower()
            for t in tags:
                b = t[1:]
                if b not in ctry or b == "Georgia": continue   # Georgia: US state tag
                ok = (b.lower() in re.sub(r"[^a-z]", "", low) or b in LT.demonym_tags(text) or LT._names_country(text, b)
                      or (b == "USA" and (LT._US_CUE_RX.search(text) or re.search(r", [A-Z]{2}(?:,|$)", loc))))
                self.assertTrue(ok, (it["id"], h, loc, b, tags))
            self.assertFalse(BANNED & set(tags) and it["id"] == "h-eea832683b272f", tags)


if __name__ == "__main__": unittest.main()
