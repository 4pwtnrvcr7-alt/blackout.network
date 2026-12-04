import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import wire_translate as WTR, wire_depth as WD


class Caps(unittest.TestCase):
    def test_memos_hold_a_full_depth_mirror(self):
        # 30k live + 60k archive rows x 3 fields went through 20k-40k caps and evicted everything each pass
        self.assertGreaterEqual(WTR.DET_MAX, 150000)
        self.assertGreaterEqual(WTR.MEM_MAX, 120000)
        self.assertGreaterEqual(WTR.KEY_MAX, 240000)

    def test_mirror_bypasses_the_request_path_verdict_memo(self):
        src = open(WD.__file__).read()
        self.assertNotIn("WT._item_junk(", src)


if __name__ == "__main__":
    unittest.main()
