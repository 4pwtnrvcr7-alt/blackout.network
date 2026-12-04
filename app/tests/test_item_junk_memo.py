import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import wire_timeline as W


class ItemJunkMemo(unittest.TestCase):
    def setUp(self):
        W._IJ.clear()
        self.calls = 0
        self.orig = W._item_junk_raw
        def counting(d):
            self.calls += 1
            return self.orig(d)
        W._item_junk_raw = counting

    def tearDown(self):
        W._item_junk_raw = self.orig
        W._IJ.clear()

    def test_same_item_is_evaluated_once_inside_the_ttl(self):
        d = {"id": "a1", "h": "Officials report a strike on a port", "s": "Details.", "r": 5, "a": "Reuters", "l": []}
        first = W._item_junk(d)
        for _ in range(50):
            self.assertEqual(W._item_junk(d), first)
        self.assertEqual(self.calls, 1)

    def test_an_item_the_translator_rewrote_is_not_memoized(self):
        d = {"id": "a9", "h": "Headline", "s": "x", "r": 5}
        orig = W._item_junk_raw
        def mutating(x):
            self.calls += 1
            x["h"] = "English headline"
            return False
        W._item_junk_raw = mutating
        W._item_junk(dict(d)); W._item_junk(dict(d))
        W._item_junk_raw = orig
        self.assertEqual(self.calls, 2)

    def test_changed_headline_is_a_new_verdict(self):
        d = {"id": "a2", "h": "One headline", "s": "x", "r": 5}
        W._item_junk(d)
        W._item_junk(dict(d, h="Another headline"))
        self.assertEqual(self.calls, 2)

    def test_ttl_zero_is_the_kill_switch(self):
        old = W._IJ_TTL
        W._IJ_TTL = 0
        try:
            d = {"id": "a3", "h": "H", "s": "x", "r": 5}
            W._item_junk(d); W._item_junk(d)
            self.assertEqual(self.calls, 2)
        finally:
            W._IJ_TTL = old


class HeldMemo(unittest.TestCase):
    def test_is_held_is_checked_once_per_item_inside_the_ttl(self):
        import wire_translate as T
        T._HELD_MEMO.clear()
        calls = []
        orig = T._is_held_raw
        T._is_held_raw = lambda d: (calls.append(1), False)[1]
        try:
            d = {"id": "hh1", "h": "Headline", "s": "x"}
            for _ in range(20):
                T.is_held(d)
            self.assertEqual(len(calls), 1)
            T.is_held(dict(d, h="Other"))
            self.assertEqual(len(calls), 2)
        finally:
            T._is_held_raw = orig
            T._HELD_MEMO.clear()

    def test_rewritten_item_is_not_memoized(self):
        import wire_translate as T
        T._HELD_MEMO.clear()
        calls = []
        orig = T._is_held_raw
        def raw(d):
            calls.append(1); d["h"] = "English"; return False
        T._is_held_raw = raw
        try:
            T.is_held({"id": "hh2", "h": "Foreign"}); T.is_held({"id": "hh2", "h": "Foreign"})
            self.assertEqual(len(calls), 2)
        finally:
            T._is_held_raw = orig
            T._HELD_MEMO.clear()


if __name__ == "__main__":
    unittest.main()
