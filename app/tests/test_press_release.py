"""Press releases, promo copy, datelines, complete sentences, clean outlet names, empty-place extraction
(Dec 4 2026, Matt t527u/t528u: PR Newswire release shown with WHERE "Not listed", a cut-off dek and a feed label as REPORTED BY)."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import press_release as P
import hub_place as HP

PRN_T = "Security Expert Corey Wild Explains What's in a Good Security Contract"
PRN_S = ("Corey Wild outlines how clear coverage hours, guard responsibilities, reporting procedures, and pricing help property owners establish "
         "dependable security services. ROCHESTER, N.Y., Dec. 4, 2026 /PRNewswire/ -- What helps property owners understand what should be included in a good...")


class Reason(unittest.TestCase):
    def test_matts_example(self):
        self.assertTrue(P.reason(PRN_T, PRN_S, ["PR Newswire energy (patent filter)"]))
        self.assertTrue(P.reason(PRN_T, ""))                  # advice headline alone

    def test_wire_services_blocked(self):
        for src, tag in (("PR Newswire", "NEW YORK, Dec. 4, 2026 /PRNewswire/ --"), ("Business Wire", "BOSTON--(BUSINESS WIRE)--"),
                         ("GlobeNewswire", "TORONTO, Dec. 4, 2026 (GLOBE NEWSWIRE) --"), ("Accesswire", "MIAMI, Dec. 4, 2026 (ACCESSWIRE) --"),
                         ("EIN Presswire", "AUSTIN, Texas, Dec. 4, 2026 (EIN Presswire) --")):
            self.assertTrue(P.reason("Acme Widgets Reports Strong Quarter", tag + " Acme said", [src]), src)
            self.assertTrue(P.reason("Acme Widgets Reports Strong Quarter", tag + " Acme said"), tag)

    def test_threats_and_official_releases_pass(self):
        self.assertIsNone(P.reason("XYZ Foods Recalls Granola Due to Undeclared Almonds",
                                   "LOS ANGELES, Dec. 4, 2026 /PRNewswire/ -- XYZ Foods is recalling granola. The FDA was notified.", ["PR Newswire"]))
        self.assertIsNone(P.reason("Sheriff's Office Warns of Scam Calls", "SPRINGFIELD, Mo., Dec. 4 /PRNewswire/ -- The Greene County Sheriff's Office", ["PR Newswire"]))
        self.assertIsNone(P.reason("Gunman kills three in Texas mall", "", ["Business Wire"]))
        self.assertIsNone(P.reason("Tornado warning for Jackson, MS", "", ["National Weather Service"]))
        self.assertIsNone(P.reason("Police announce arrest in downtown shooting", ""))
        self.assertIsNone(P.reason("Microsoft Launches Emergency Patch for Zero-Day", ""))
        self.assertIsNone(P.reason("FDA Press Releases: FDA warns about contaminated eye drops", "", ["FDA Press Releases"]))

    def test_corporate_and_advice_copy_blocked(self):
        for t in ("Acme Corp Announces New Platform", "5 Tips for Choosing a Roofing Contractor", "How to Choose a Guard Company",
                  "Dr. Lee Explains What to Look for in a Dentist", "Smith & Co. Celebrates Grand Opening"):
            self.assertTrue(P.reason(t, ""), t)

    def test_plain_news_untouched(self):
        for t in ("Magnitude 6.8 earthquake strikes off Mexico", "Two killed in I-95 crash near Richmond", "Senate passes spending bill",
                  "Russia launches missile strike on Kharkiv", "DoorDash systems were hacked using automated AI tools"):
            self.assertIsNone(P.reason(t, ""), t)

    def test_kill_switch(self):
        os.environ["BN_PRESS_RELEASE_FILTER"] = "0"
        try:
            self.assertIsNone(P.reason(PRN_T, PRN_S, ["PR Newswire"]))
        finally:
            os.environ.pop("BN_PRESS_RELEASE_FILTER", None)


class Text(unittest.TestCase):
    def test_dateline_and_strip(self):
        self.assertEqual(P.dateline(PRN_S), "ROCHESTER, N.Y.")
        self.assertEqual(P.dateline("WASHINGTON (AP) — The Senate voted"), "WASHINGTON")
        self.assertEqual(P.dateline("Fire in Austin, Texas, on Dec. 3 - a man"), "")
        out = P.strip_dateline(PRN_S)
        for bad in ("PRNewswire", "ROCHESTER", "Dec. 4, 2026 /", "--"):
            self.assertNotIn(bad, out)
        self.assertEqual(P.strip_dateline("NEW YORK, Dec. 4, 2026 (GLOBE NEWSWIRE) -- Acme said it shipped."), "Acme said it shipped.")
        self.assertEqual(P.strip_dateline("ROCHESTER, N.Y. (AP) — A man was shot."), "A man was shot.")

    def test_complete_never_mid_sentence(self):
        c = P.complete(P.strip_dateline(PRN_S))
        self.assertTrue(c.endswith("services."), c)
        self.assertNotIn("good", c.split(".")[-2] if c.count(".") > 1 else "")
        self.assertEqual(P.complete("The quake hit at 3 a.m. on Nov. 5. Officials said no tsunami was expected and the second shock was"), "The quake hit at 3 a.m. on Nov. 5.")
        self.assertEqual(P.complete("A single sentence that never finishes because the feed cut it at the character limit and then"), "")
        self.assertEqual(P.complete("One. Two is cut…"), "One.")
        self.assertEqual(P.complete("Quake near N.Y. coast on Dec. 4. Second."), "Quake near N.Y. coast on Dec. 4. Second.")

    def test_clean_outlet(self):
        self.assertEqual(P.clean_outlet("PR Newswire energy (patent filter)"), "PR Newswire")
        self.assertEqual(P.clean_outlet("The Verge (patent filter)"), "The Verge")
        self.assertEqual(P.clean_outlet("Phys.org technology news (patent filter)"), "Phys.org technology news")
        self.assertEqual(P.clean_outlet("USDA APHIS (Federal Register): animal and plant disease emergencies"), "USDA APHIS")
        self.assertEqual(P.clean_outlet("Google News: ad-hoc-news.de"), "ad-hoc-news.de")
        self.assertEqual(P.clean_outlet("NYT Obituaries (section)"), "NYT Obituaries")
        self.assertEqual(P.clean_outlet("Dhaka Tribune"), "Dhaka Tribune")
        self.assertNotIn("patent filter", P.clean_outlet("anything (patent filter)"))


class Places(unittest.TestCase):
    L = staticmethod(lambda t, s="", src="": HP.locate(t, s, "", src)["label"])

    def test_matts_example(self):
        self.assertEqual(self.L(PRN_T, PRN_S, "PR Newswire energy (patent filter)"), "Rochester, NY, USA")

    def test_datelines(self):
        self.assertEqual(self.L("Man shot", "ROCHESTER, N.Y. (AP) — A man was shot"), "Rochester, NY, USA")
        self.assertEqual(self.L("Fire crews", "SPRINGFIELD, Mo. — Fire crews"), "Springfield, MO, USA")
        self.assertEqual(self.L("Senate vote", "WASHINGTON (AP) — The Senate"), "Washington, DC, USA")
        self.assertEqual(self.L("Quarter", "TORONTO, Dec. 4, 2026 /CNW/ - Acme"), "Toronto, Ontario, Canada")
        self.assertEqual(self.L("Fire", "O'FALLON, Ill., Dec. 3 -- x"), "O'Fallon, IL, USA")

    def test_ap_abbreviations_in_body(self):
        self.assertEqual(self.L("Crash on I-90", "A crash near Albany, N.Y. killed two"), "Albany, NY, USA")
        self.assertEqual(self.L("Flooding", "Rivers rose in Charleston, W.Va. overnight"), "Charleston, WV, USA")

    def test_no_false_positives(self):
        for t, s in (("Acronis security advisory", "A security advisory was published."), ("Nothing here", "Some generic text without any place at all. It says things."),
                     ("Chinese-speaking hackers spied on dozens of organizations", ""), ("Russian hackers hit a hospital", "")):
            self.assertIsNone(self.L(t, s), t)

    def test_institution_demonym_and_official_feeds(self):
        self.assertEqual(self.L("Polish public health institute restricts IT access after cyber incident", "", "The Record (Recorded Future News)"), "Poland")
        self.assertEqual(self.L("Severe Thunderstorms", "Localised damages", "South Africa: South African Weather Service"), "South Africa")

    def test_version_bumped_for_backfill(self):
        self.assertGreaterEqual(HP.VERSION, 4)


class Wiring(unittest.TestCase):
    def test_pr_feeds_retired(self):
        import wire_hub_sources as S
        txt = open(S.__file__, encoding="utf-8").read()
        self.assertNotIn("prnewswire.com/rss", txt)

    def test_wire_block_and_gates(self):
        import wire_block as WB, story_gates as SG, wire_qa_gate as QG
        self.assertTrue(WB.story_blocked(PRN_T, ["PR Newswire energy (patent filter)"], None, PRN_S))
        self.assertFalse(WB.story_blocked("Two killed in I-95 crash near Richmond", ["WTVR"], None, ""))
        self.assertTrue(WB.row_blocked({"title": PRN_T, "brief": PRN_S, "links": [{"source": "PR Newswire", "url": "https://www.prnewswire.com/x.html"}]}))
        self.assertTrue(SG.selection_block_reason({"title": PRN_T, "brief": PRN_S}))
        self.assertIsNone(SG.selection_block_reason({"title": "Tornado warning for Jackson, MS", "brief": "x"}))
        self.assertTrue(QG.entertainment_reason(PRN_T))

    def test_x7_skips_press_release(self):
        import x7_poster as X
        ok, why = X.eligible({"id": "h-1", "r": 7, "k": "other", "h": "Acme Announces New Platform", "d": "NEW YORK, Dec. 4 /PRNewswire/ -- Acme", "src": ["PR Newswire"]},
                             {"min_rank": 7})
        self.assertFalse(ok)


class StoryPage(unittest.TestCase):
    """story_v4.render on stubbed rows: place from the dateline, no wire boilerplate, no cut sentence, clean outlet, press release -> 410."""
    CASES = {
        "h-aaaaaaaaaaaaaa": ("Man shot outside Rochester bar, police say", "",
                             "WHAT: ROCHESTER, N.Y. (AP) \u2014 A man was shot outside a downtown bar early Thursday, police said. Officers found the victim on Main Street. "
                             "Investigators asked anyone with video to call the Rochester Police Department.", "The Verge (patent filter)"),
        "h-bbbbbbbbbbbbbb": (PRN_T, "Not listed", "WHAT: " + PRN_S, "PR Newswire energy (patent filter)"),
        "h-cccccccccccccc": ("Recall: XYZ Foods granola may contain undeclared almonds", "Not listed",
                             "WHAT: LOS ANGELES, Dec. 4, 2026 /PRNewswire/ -- XYZ Foods is recalling 12-ounce bags of granola because they may contain undeclared almonds, the FDA said. "
                             "No illnesses have been reported. Customers should return the product for a refund.", "PR Newswire releases (patent filter)"),
        "h-dddddddddddddd": ("Fire damages warehouse in Tulsa", "", "WHAT: A fire damaged a warehouse in Tulsa early Friday. Crews stayed on scene while investigators worked, and the cause of the fire is still...", "KJRH"),
        "h-eeeeeeeeeeeeee": ("Markets close mixed after a quiet session", "", "WHAT: Stocks finished mixed after a quiet session as traders waited for the next policy decision.", "Reuters"),
    }

    def setUp(self):
        import json, story, story_v4 as S
        self.S = S
        self._old = (story._known_row, story._ensure_writeup, S._pool_row, S._pool_items, S._note)
        def known(cid):
            t, loc, brief, src = self.CASES[cid]
            return ({"cluster_id": cid, "title": t, "location": loc, "brief": brief, "rank": 3, "category": "other",
                     "links": json.dumps([{"source": src, "url": "https://example.com/x"}]), "first_seen": "2026-12-04T15:05:01Z",
                     "updated": "2026-12-04T15:05:01Z", "families": "", "n_items": 1, "lat": None, "lon": None}, [])
        story._known_row = known; story._ensure_writeup = lambda *a, **k: None
        S._pool_row = lambda cid: {}; S._pool_items = lambda: []; S._note = lambda cid: {}

    def tearDown(self):
        import story
        story._known_row, story._ensure_writeup, self.S._pool_row, self.S._pool_items, self.S._note = self._old

    @staticmethod
    def text(x):
        import re, html
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()

    def test_press_release_is_gone(self):
        with self.assertRaises(self.S.Gone):
            self.S.render("h-bbbbbbbbbbbbbb", live=True)

    def test_where_from_dateline_and_clean_text(self):
        import re
        h = self.S.render("h-aaaaaaaaaaaaaa", live=True)
        self.assertIn("Rochester, New York, USA", h)
        self.assertNotIn("Not listed", h)
        self.assertNotIn("(AP)", h)
        self.assertNotIn("patent filter", h)
        beats = [self.text(b) for b in re.findall(r'<p class="s4-beat[^"]*">(.*?)</p>', h, re.S)]
        self.assertTrue(beats and beats[-1].endswith("Department."), beats)
        self.assertIn("The Verge", h)

    def test_official_recall_passes_with_clean_text(self):
        h = self.S.render("h-cccccccccccccc", live=True)
        self.assertNotIn("PRNewswire", h)
        self.assertIn("Los Angeles, California, USA", h)
        self.assertNotIn("patent filter", h)

    def test_cut_feed_text_never_ends_mid_sentence(self):
        import re
        h = self.S.render("h-dddddddddddddd", live=True)
        beats = [self.text(b) for b in re.findall(r'<p class="s4-beat[^"]*">(.*?)</p>', h, re.S)]
        self.assertTrue(beats)
        for b in beats:
            self.assertRegex(b, r"[.!?]$")
        self.assertNotIn("still", beats[-1])
        dek = re.search(r'<p class="s4-dek">(.*?)</p>', h, re.S)
        self.assertRegex(self.text(dek.group(1)), r"[.!?]$")

    def test_show_on_map_beside_post_on_x_when_place_is_known(self):
        h = self.S.render("h-aaaaaaaaaaaaaa", live=True)
        href = self.S.map_story_href("h-aaaaaaaaaaaaaa")
        self.assertEqual(href, "/map?story=h-aaaaaaaaaaaaaa&s=x")
        self.assertIn("Show on map", h)
        self.assertNotIn("View on map", h)
        # outlined pill (not the solid fill used for Post on X), and it sits in the same share row
        self.assertIn('href="/map?story=h-aaaaaaaaaaaaaa&amp;s=x"', h)
        self.assertIn("<span>Show on map</span>", h)
        self.assertNotIn('s4-pill-solid" href="/map?story=', h)
        share = h.split('s4-pills-c')[1].split("</div>")[0]
        self.assertIn("Show on map", share)
        self.assertIn("Post on X", share)
        self.assertLess(share.find("Show on map"), share.find("Post on X"))

    def test_show_on_map_omitted_without_location(self):
        h = self.S.render("h-eeeeeeeeeeeeee", live=True)
        self.assertNotIn("Show on map", h)
        self.assertNotIn("/map?story=h-eeeeeeeeeeeeee", h)
        self.assertIn("Post on X", h)


if __name__ == "__main__":
    unittest.main()
