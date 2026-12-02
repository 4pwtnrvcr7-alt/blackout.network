"""GA4 UTM tags in newsletter links (Matt t2213u, Dec 1 2026). Run: cd app && python3 -m unittest tests.test_nl_utm_ga4 -v
Temp files only; network blocked."""
import json, os, socket, sys, tempfile, unittest, urllib.error
TMP = tempfile.mkdtemp(prefix="nlutm_")
for k, v in {"NEWSLETTER_DB": "nl.db", "NEWSLETTER_SRC_DB": "src.db", "NEWSLETTER_CONFIG": "nl_config.json", "NEWSLETTER_OUTBOX": "outbox",
             "NEWSLETTER_ENV": "creds/newsletter.env", "NEWSLETTER_PASSFILE": "PASS.txt", "NEWSLETTER_LOG": "nl.log", "NEWSLETTER_BO_CONFIG": "bo.json"}.items():
    os.environ[k] = os.path.join(TMP, v)
os.environ["NEWSLETTER_NO_WORKER"] = "1"
open(os.path.join(TMP, "PASS.txt"), "w").write("test-passcode\n"); json.dump({}, open(os.path.join(TMP, "bo.json"), "w"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
def _blocked(*a, **k): raise RuntimeError("network access attempted during tests")
socket.socket.connect = _blocked; socket.create_connection = _blocked
import newsletter as NL

HTML = ('<a href="https://blackout.network/wire/0123456789abcdef?since=x">s</a><a href="https://blackout.network/#wire">w</a>'
        '<a href="https://blackout.network/newsletter/unsubscribe?token=abc">u</a><a href="https://blackout.network/newsletter/manage?token=abc">m</a>'
        '<a href="https://blackout.network/newsletter/stop_tracking?token=abc">st</a><a href="https://blackout.network/newsletter/confirm?token=abc">c</a>'
        '<a href="https://example.org/a">x</a><a href="https://blackout.network/newsletter?utm_source=email&amp;utm_medium=forward">f</a>'
        '<a href="https://blackout.network/story/hormuz-swap?utm_source=newsletter&amp;utm_medium=email&amp;utm_campaign=morning-2026-12-01">v</a>')
TEXT = "Read: https://blackout.network/wire/0123456789abcdef\nUnsubscribe: https://blackout.network/newsletter/unsubscribe?token=abc\n"

class UTM(unittest.TestCase):
    def test_campaign_names(self):
        for a, b in (("morning-2026-12-01", "morning_brief"), ("evening-2026-12-01", "evening_brief"), ("breaking-2026-12-01", "breaking_alert"),
                     ("trending-2026-12-01", "trending_alert"), ("crime_alert", "crime_alert")):
            self.assertEqual(NL.utm_campaign(a), b)
    def test_tagging(self):
        h, t = NL.utm_tag(HTML, TEXT, "evening-2026-12-01")
        self.assertIn("/wire/0123456789abcdef?since=x&amp;utm_source=newsletter&amp;utm_medium=email&amp;utm_campaign=evening_brief&amp;utm_content=story_0123456789abcdef", h)
        self.assertIn("https://blackout.network/?utm_source=newsletter&amp;utm_medium=email&amp;utm_campaign=evening_brief&amp;utm_content=wire#wire", h)
        self.assertIn("/story/hormuz-swap?utm_source=newsletter&amp;utm_medium=email&amp;utm_campaign=evening_brief&amp;utm_content=story_hormuz-swap", h)
        self.assertEqual(h.count("utm_campaign=morning"), 0)
        for clean in ("unsubscribe?token=abc\"", "manage?token=abc\"", "stop_tracking?token=abc\"", "confirm?token=abc\"", "https://example.org/a\"",
                      "utm_source=email&amp;utm_medium=forward\""):
            self.assertIn(clean, h)
        self.assertIn("wire/0123456789abcdef?utm_source=newsletter&utm_medium=email&utm_campaign=evening_brief&utm_content=story_0123456789abcdef", t)
        self.assertIn("unsubscribe?token=abc\n", t)
    def test_untracked_mail_is_stripped(self):
        h, t = NL.utm_tag(HTML, TEXT, "morning-2026-12-01")
        c = dict(NL.cfg(), tracked_from_email="hello@news.blackout.network")
        m = NL.build_mime("a@b.com", "s", h, t, "https://blackout.network/newsletter/unsubscribe?token=abc", "issue", c, tracked=False)
        hb = m.get_body(preferencelist=("html",)).get_content(); tb = m.get_body(preferencelist=("plain",)).get_content()
        self.assertNotIn("utm_source=newsletter", hb + tb); self.assertIn("utm_medium=forward", hb)
        self.assertIn("/wire/0123456789abcdef?since=x\"", hb); self.assertIn("hello@blackout.network", str(m["From"]))
        m = NL.build_mime("a@b.com", "s", h, t, None, "issue", c, tracked=True)
        hb = m.get_body(preferencelist=("html",)).get_content()
        self.assertIn("utm_campaign=morning_brief", hb); self.assertIn("hello@news.blackout.network", str(m["From"]))
    def test_tracked_domain_refused_falls_back_to_apex(self):
        c = dict(NL.cfg(), tracked_from_email="hello@news.blackout.network")
        m = NL.build_mime("a@b.com", "s", "<p>x</p>", "x", None, "issue", c, tracked=True); m["X-BN-Idem"] = "k1"
        calls = []
        def fake(url, p, h):
            calls.append((p["from"], h.get("Idempotency-Key")))
            if "news." in p["from"]: raise urllib.error.HTTPError(url, 403, "domain not verified", {}, None)
            return 200, '{"id": "abc"}'
        o_http, o_ss, o_env, o_cfg = NL._http_json, NL.sender_status, NL.env, NL.cfg
        NL._http_json = fake; NL.sender_status = lambda kind="issue": {"mode": "resend"}; NL.env = lambda: {"RESEND_API_KEY": "x" * 12}; NL.cfg = lambda: c
        try: ok, mode, f, err = NL.deliver(m, "issue", 1)
        finally: NL._http_json, NL.sender_status, NL.env, NL.cfg = o_http, o_ss, o_env, o_cfg
        self.assertTrue(ok); self.assertEqual(f, "resend:abc")
        self.assertIn("news.blackout.network", calls[0][0]); self.assertIn("<hello@blackout.network>", calls[1][0]); self.assertEqual(calls[1][1], "k1-apex")
    def test_repo_config_tracked_identity(self):
        d = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "newsletter_config.json")))
        self.assertEqual(d["tracked_from_email"], "hello@news.blackout.network"); self.assertEqual(d["from_email"], "hello@blackout.network")
    def test_ga4_newsletter_click_event(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server.py")).read()
        self.assertIn("T('newsletter_click'", src); self.assertIn("nq.get('utm_source')==='newsletter'&&nq.get('utm_medium')==='email'", src)

if __name__ == "__main__": unittest.main()
