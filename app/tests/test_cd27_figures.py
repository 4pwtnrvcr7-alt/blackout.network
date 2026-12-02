"""Dec 2 2026 CD-27: official political / figures coverage on the Wire and Heat Map."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_hub_sources as WS
import wire_hub as WH
import wire_timeline as WT
import wire_relevance as WR
import figures as F
import hub_place as HP
import story_writer as SW

class Catalog(unittest.TestCase):
    def test_cd27_feeds_present(self):
        ids = {s["id"] for s in WS.S}
        self.assertGreaterEqual(sum(1 for i in ids if i.startswith("cd27_")), 50)
        self.assertIn("cd27_wh_briefings", ids)
        self.assertIn("cd27_uk_pmo", ids)
        self.assertIn("cd27_sec_tesla", ids)
        self.assertIn("cd27_un_sg2", ids)
        self.assertTrue(any(s["id"] == "mac_p_www_whitehouse_gov_white_house_news" and s["cat"] == "political" and s["official"] for s in WS.S))
        dod = next(s for s in WS.S if s["id"] == "dod_news")
        self.assertTrue(dod["official"])
        self.assertFalse(any("news.google." in (s["url"] or "") or "t.me" in (s["url"] or "") or "youtube.com" in (s["url"] or "") for s in WS.S if s["id"].startswith("cd27_")))

    def test_new_source_homes(self):
        self.assertEqual(HP.source_home("White House briefings and statements").get("cc"), "US")
        self.assertEqual(HP.source_home("UK Prime Minister's Office").get("cc"), "GB")
        self.assertEqual(HP.source_home("Governo italiano").get("cc"), "IT")
        self.assertEqual(HP.source_home("Australian Prime Minister RSS").get("cc"), "AU")
        self.assertEqual(HP.source_home("Presidencia do Brasil (Planalto)").get("cc"), "BR")

class Categories(unittest.TestCase):
    def test_cat_for_keeps_political_and_people(self):
        self.assertEqual(WH._cat_for("President signs a trade agreement with Japan", "political"), "political")
        self.assertEqual(WH._cat_for("Tesla files an annual report", "people"), "people")
        # title rules still win
        self.assertEqual(WH._cat_for("Earthquake strikes California", "political"), "natural disaster")

    def test_filter_aliases(self):
        self.assertEqual(WT._keys("figures", WT._CAT_KEYS), {"people"})
        self.assertEqual(WT._keys("gov,government", WT._CAT_KEYS), {"politics"})
        self.assertEqual(WT._keys("political", WT._CAT_KEYS), {"politics"})
        self.assertEqual(WT.cat_key("figures", "A named executive change", False), "people")
        self.assertEqual(WT.cat_key("gov", "A budget vote in the Senate", False), "politics")
        self.assertEqual(WT.cat_key("", "White House issues an executive order on tariffs", False), "politics")
        # existing scandal rule still wins
        self.assertEqual(WT.cat_key("political", "Governor resigns amid corruption scandal", False), "scandal")

class Relevance(unittest.TestCase):
    def test_official_and_gov_action_pass(self):
        self.assertIsNone(WR.offtopic("President signs executive order on energy", "political", 3, ["www.whitehouse.gov"]))
        self.assertIsNone(WR.offtopic("White House issues a presidential memorandum", "political", 2, ["www.npr.org"]))
        self.assertIsNone(WR.offtopic("Tesla files a Form 8-K with the SEC", "people", 2, ["www.sec.gov"]))
        self.assertEqual(WR.offtopic("Why Productivity Hacks Fail This Year", "", 2, ["example.com"]), "not threat news")

class Figures(unittest.TestCase):
    def test_new_figures_match(self):
        self.assertTrue(F.matches("melania", "First Lady Melania Trump visited a hospital"))
        self.assertTrue(F.matches("starmer", "Prime Minister of the United Kingdom Keir Starmer arrived"))
        self.assertTrue(F.matches("rutte", "NATO secretary-general Mark Rutte warned allies"))
        self.assertTrue(F.matches("cook", "Apple CEO Tim Cook announced the change"))
        self.assertTrue(F.matches("nadella", "Satya Nadella spoke to staff"))
        self.assertFalse(F.matches("cook", "A cook was injured in the kitchen fire"))
        self.assertFalse(F.matches("melania", "The first lady of France arrived"))

class Writeup(unittest.TestCase):
    def test_implication_line(self):
        line = SW._implication("political", "President signs executive order on steel tariffs", True)
        self.assertIn("presidential action", line.lower())
        self.assertNotRegex(line, r"(?i)\b(verified|first|before the news)\b")
        sec = SW._implication("people", "Tesla files an SEC 8-K on a leadership change", True)
        self.assertIn("regulatory filing", sec.lower())

if __name__ == "__main__":
    unittest.main()
