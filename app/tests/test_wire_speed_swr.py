import os, sys, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import wire_timeline as W


class PageSwr(unittest.TestCase):
    def setUp(self):
        self.n = 0
        self.ttl = (W._PH_TTL, W._PP_TTL)
        W._PH_TTL, W._PP_TTL = 6.0, 5.0
        self.orig = W._page_html_build
        def build():
            self.n += 1
            return "<html>%d</html>" % self.n
        W._page_html_build = build
        W._PH.update(html=None, at=0.0, busy=False)

    def tearDown(self):
        W._page_html_build = self.orig
        W._PH_TTL, W._PP_TTL = self.ttl
        W._PH.update(html=None, at=0.0, busy=False)

    def test_fresh_copy_is_reused(self):
        a = W.page_html(); b = W.page_html()
        self.assertEqual(a, b); self.assertEqual(self.n, 1)

    def test_stale_copy_is_served_at_once_and_rebuilt_in_background(self):
        a = W.page_html()
        W._PH["at"] = time.time() - W._PH_TTL - 1
        b = W.page_html()
        self.assertEqual(a, b)                       # the visitor never waits for the rebuild
        for _ in range(100):
            if self.n >= 2 and not W._PH["busy"]: break
            time.sleep(0.02)
        self.assertEqual(self.n, 2)
        self.assertEqual(W.page_html(), "<html>2</html>")

    def test_too_old_copy_is_rebuilt_in_line(self):
        W.page_html()
        W._PH["at"] = time.time() - W._PH_MAX_STALE - 1
        self.assertEqual(W.page_html(), "<html>2</html>")

    def test_pool_payload_stale_copy_is_served_at_once(self):
        W._PP.update(k=None, t=0.0, v=None, busy=False)
        a = W.pool_payload()
        self.assertIs(W.pool_payload(), a)
        W._PP["t"] = time.time() - W._PP_TTL - 1
        self.assertIs(W.pool_payload(), a)           # stale: same object, rebuild runs in the background
        for _ in range(100):
            if not W._PP["busy"] and W._PP["v"] is not a: break
            time.sleep(0.02)
        self.assertIsNot(W._PP["v"], a)

    def test_gil_switch_interval_is_lowered_for_requests(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "render_app.py")).read()
        self.assertIn("sys.setswitchinterval(", src)
        self.assertIn('"BN_SWITCH_INTERVAL_S", "0.001"', src)


if __name__ == "__main__":
    unittest.main()
