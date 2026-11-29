"""Complete Wire titles going forward: story H1, no ellipsis, acronyms, hidden duplicate dek."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import story

FULL = "Us army courts data center developers keep military bases powered potential grid outages"
DEK = "US Army courts data center developers to keep military bases powered in potential grid outages"


class StoryH1(unittest.TestCase):
    def test_h1_is_complete_and_hides_duplicate_dek(self):
        html = story._h1(FULL, what=DEK)
        # Rebuild from the fuller source wording when it is given as the dek.
        self.assertIn(DEK, html)
        self.assertNotIn("…", html)
        self.assertNotIn("<p class=\"dek\">", html)

    def test_h1_keeps_a_dek_that_adds_facts(self):
        extra = "The Army is asking developers to site backup generation at several bases."
        html = story._h1(FULL, what=extra)
        self.assertIn("<p class=\"dek\">", html)
        self.assertIn(extra, html)
        self.assertIn(">US army courts", html)

    def test_h1_source_ignores_truncated_dek_note(self):
        title = (
            "New missile wreckage found in Yemen provides further evidence that Saudi Arabia "
            "is using Chinese DF-15A ballistic missiles. Saudi Arabia has not officially "
            "confirmed their acquisition or use in combat. militarnyi.com/en/news/new…"
        )
        cut = "New missile wreckage found in Yemen provides further evidence that Saudi Arabia is using Chinese DF-15A…"
        src = story._h1_source(title, cut)
        self.assertIn("ballistic missiles", src)
        self.assertTrue(len(src) > len(cut))
        html = story._h1(src)
        self.assertIn("ballistic missiles", html)
        # The stored cluster title may itself end in a source-URL ellipsis; the mid-headline cut must not be used.
        self.assertNotIn("DF-15A…", html)

    def test_h1_source_keeps_a_complete_dek_note(self):
        title = "US Army courts data center developers"
        note = "US Army courts data center developers to keep military bases powered in potential grid outages"
        self.assertEqual(story._h1_source(title, note), note)


if __name__ == "__main__":
    unittest.main()
