"""Story v4 PREVIEW (/preview/story/<id>, Matt t463u/t468u/t469u): gate, noindex, honest charts."""
from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import addons  # noqa: E402
import story_v4 as S  # noqa: E402


class T(unittest.TestCase):
    def test_route_registered(self):
        self.assertEqual(addons.ROUTES.get("/preview/story"), "story_v4")

    def test_bad_paths_404(self):
        for p in ("/preview/story/", "/preview/story/xyz", "/preview/story/../../etc", "/preview/story/h-zz"):
            self.assertEqual(S.handle_get(p, {})[0], 404, p)

    def test_kill_switch(self):
        os.environ["BN_STORY_V4_PREVIEW"] = "0"
        try:
            self.assertEqual(S.handle_get("/preview/story/h-3cf7d66f2cf11e", {})[0], 404)
        finally:
            os.environ.pop("BN_STORY_V4_PREVIEW", None)

    def test_live_kill_switch_and_classic(self):
        os.environ["BN_STORY_V4_LIVE"] = "0"
        try:
            self.assertFalse(S.live_on())
            self.assertIsNone(S.live("h-3cf7d66f2cf11e", {}, {}))
        finally:
            os.environ.pop("BN_STORY_V4_LIVE", None)
        self.assertTrue(S.live_on())
        self.assertIsNone(S.live("h-3cf7d66f2cf11e", {"layout": ["classic"]}, {}))

    def test_story_py_routes_wire_ids_to_v4(self):
        src = open(os.path.join(os.path.dirname(S.__file__), "story.py"), encoding="utf-8").read()
        self.assertIn("_story_v4_live(m4.group(1), qs, headers)", src)
        self.assertIn("is_social_crawler", src)

    def test_group_keys(self):
        self.assertEqual(S._group_key({"loc": "Raleigh, NC, USA"}, False), "North Carolina")
        self.assertEqual(S._group_key({"loc": "North Carolina, USA"}, False), "North Carolina")
        self.assertEqual(S._group_key({"loc": "Kyiv, Ukraine"}, False), "Outside the US")
        self.assertIsNone(S._group_key({"loc": ""}, False))
        self.assertEqual(S._group_key({"h": "Tornado Warning for Harris, TX"}, True), "Tornado Warning")
        self.assertEqual(S._group_key({"h": "Storm knocks out power"}, True), "Weather news")

    def test_chart_never_invents_uncovered_hours(self):
        now = datetime(2026, 12, 4, 3, 30, tzinfo=timezone.utc)
        pool = [{"id": f"h-{i:06x}", "t": (now - timedelta(hours=i % 5, minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ"), "k": "crime",
                 "h": f"Story {i}", "r": 5, "loc": "Raleigh, NC, USA"} for i in range(30)]
        d = {"pr": {"k": "crime"}, "cat": "crime", "seen": now - timedelta(hours=1), "rank": 7, "title": "x", "loc": "Raleigh, NC, USA"}
        cd = S.chart_data(d, pool, now=now)
        self.assertLessEqual(cd["nh"], 6)
        self.assertEqual(len(cd["hours"]), cd["nh"])
        self.assertEqual(sum(h["n"] for h in cd["hours"]), 30)
        self.assertTrue(any(s["own"] for s in cd["slices"]))

    def test_chart_respects_pool_scan_edge(self):
        now = datetime(2026, 12, 4, 3, 30, tzinfo=timezone.utc)
        pool = [{"id": f"h-{i:06x}", "t": (now - timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ"), "k": "crime", "h": f"S {i}", "r": 7,
                 "loc": "Raleigh, NC, USA"} for i in range(20)]
        d = {"pr": {"k": "crime"}, "cat": "crime", "seen": now, "rank": 7, "title": "x", "loc": "Raleigh, NC, USA"}
        cd = S.chart_data(d, pool, now=now, edge=now - timedelta(hours=5, minutes=30))
        self.assertLessEqual(cd["nh"], 6)

    def test_brief_sentences_keep_abbreviations(self):
        ss = S._brief_sents("A fire broke out on Thursday, Dec. 3, at a site. Mr. Smith said the U.S. was told. It ended.")
        self.assertEqual(len(ss), 3)
        self.assertTrue(ss[0].endswith("at a site."))

    def test_brief_beats_keep_every_sentence(self):
        txt = " ".join(f"Sentence number {i} is here." for i in range(7))
        beats = S._brief_beats(txt)
        self.assertEqual(" ".join(beats), txt)
        self.assertEqual(beats[0], "Sentence number 0 is here.")

    def test_note_uses_alias_before_the_automatic_writeup(self):
        import json, tempfile, story_report as SR
        d = tempfile.mkdtemp(); p = os.path.join(d, "sr.json")
        json.dump({"notes": {"aaaaaaaaaaaaaaaa": {"what_happened": "Desk text.", "edition": "Dec 4 morning brief"}},
                   "alias": {"bbbbbbbbbbbbbbbb": "aaaaaaaaaaaaaaaa"}}, open(p, "w"))
        old = SR.REPORTS; SR.REPORTS = p; SR._RC.update(mt=None, v={})
        try:
            self.assertEqual(S._note("aaaaaaaaaaaaaaaa").get("what_happened"), "Desk text.")
            self.assertEqual(S._note("bbbbbbbbbbbbbbbb").get("what_happened"), "Desk text.")
        finally:
            SR.REPORTS = old; SR._RC.update(mt=None, v={})


    def test_brief_sentences_keep_approx_and_nov(self):
        ss = S._brief_sents(
            "A preliminary magnitude 6.8 earthquake struck Chiapas, Mexico, on Nov. 30, 2026, at 13:35:59 UTC (8:36 a.m. ET), according to the Pacific Tsunami Warning Center. "
            "The record places this in Southeast of Easter Island (approx. -35.93, -102.84). The location in the record is Southeast of Easter Island (approx. -35.93, -102.84)."
        )
        self.assertEqual(len(ss), 3)
        self.assertTrue(ss[0].startswith("A preliminary"))
        self.assertIn("Nov. 30, 2026", ss[0])
        self.assertIn("8:36 a.m. ET", ss[0])
        self.assertIn("approx. -35.93", ss[1])
        self.assertTrue(ss[1].endswith(").") or "approx." in ss[1])

    def test_desk_prose_keeps_every_sentence_of_a_long_brief(self):
        txt = " ".join(f"Sentence number {i} is here." for i in range(10))
        note = {"what_happened": "Short lead.", "story": {"sections": {"happened": txt}}}
        beats = S._desk_prose(note)
        self.assertEqual(" ".join(beats), txt)
        self.assertGreater(len(beats), 1)
        self.assertTrue(beats[-1].endswith("is here."))

    def test_lead_dek_prefers_story_lead(self):
        lead = "A fire broke out on Thursday evening, Dec. 3, at a production site near Sarov."
        why = "A fire at a nuclear-weapons research centre raises questions about safety and disclosure."
        generic = "A low-risk story in Sarov, from the reports we track. Logged Dec 4, 2026 5:33 AM ET."
        self.assertEqual(S._lead_dek([lead, "More facts follow."], why, why), lead)
        self.assertEqual(S._lead_dek([lead], generic, why), lead)
        self.assertTrue(S._is_generic_dek(generic))
        self.assertFalse(S._is_generic_dek(lead))


    def test_lead_dek_ignores_mismatched_story_dek(self):
        lead = "The National Weather Service office in Jackson MS issued a Tornado Warning at 7:53 AM ET for Hinds, MS."
        other = "A radar-confirmed tornado was located near Robertsdale and Silverhill early Thursday, moving northeast at 25 mph."
        self.assertEqual(S._lead_dek([lead, "More."], other, "A different why."), lead)
        self.assertEqual(S._lead_dek([lead], other, other), lead)

    def test_nws_remainder_keeps_impact_sentences(self):
        already = ["The National Weather Service office in Mobile AL issued a Tornado Warning at 6:42 AM ET for Baldwin, AL."]
        desc = (
            "At 542 AM CST, a tornado producing storm was located over Silverhill, or near Robertsdale, moving northeast at 25 mph.\n\n"
            "HAZARD...Damaging tornado.\n\n"
            "IMPACT...Flying debris will be dangerous to those caught without shelter. Mobile homes will be damaged or destroyed."
        )
        extra = S._nws_desc_remainder(desc, already)
        joined = " ".join(extra)
        self.assertIn("Flying debris", joined)
        self.assertIn("Mobile homes", joined)
        self.assertTrue(joined.rstrip().endswith((".", "!", "?")))

    def test_render_keeps_brief_label_class_and_full_text(self):
        src = open(S.__file__, encoding="utf-8").read()
        self.assertIn('class="s4-brief-lab"', src)
        self.assertIn('<p class="s4-an-k">Analysis</p>', src)
        self.assertIn("_desk_prose", src)
        self.assertIn("_lead_dek", src)
        # the old sentence caps must not remain on story body text
        self.assertNotIn("prose.extend(_sentences(wh)[:6])", src)
        self.assertNotIn("_sentences(_clean(d[\"what\"]))[:4]", src)

    def test_no_banned_copy(self):
        src = open(S.__file__, encoding="utf-8").read().lower()
        for w in ("verified", "before the news", "first to report"):
            self.assertNotIn(w, src)


if __name__ == "__main__":
    unittest.main()
