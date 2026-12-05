"""Dec 5 2026: a Morning/Evening Brief never sends quiet filler or fewer than 7 new stories.
If the strict gates leave the build short, ensure_top_stories keeps pulling real wire stories
(rank 3+ first, then lower, deduped). qa_gate blocks a short or quiet send.
Run: cd app && NEWSLETTER_NO_WORKER=1 python3 -m unittest tests.test_brief_seven_floor -v"""
import json, os, sqlite3, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_TMP = tempfile.mkdtemp(prefix="nlfloor_")
for _k, _v in {"NEWSLETTER_DB": "nl.db", "NEWSLETTER_SRC_DB": "src.db", "NEWSLETTER_CONFIG": "nl_config.json", "NEWSLETTER_OUTBOX": "outbox",
               "NEWSLETTER_ENV": "creds/newsletter.env", "NEWSLETTER_PASSFILE": "PASS.txt", "NEWSLETTER_LOG": "nl.log", "NEWSLETTER_BO_CONFIG": "bo.json"}.items():
    os.environ.setdefault(_k, os.path.join(_TMP, _v))
os.environ["NEWSLETTER_NO_WORKER"] = "1"; os.environ["NEWSLETTER_SECRET"] = "x" * 40
os.makedirs(os.path.dirname(os.environ["NEWSLETTER_ENV"]), exist_ok=True)
if not os.path.exists(os.environ["NEWSLETTER_CONFIG"]):
    open(os.environ["NEWSLETTER_CONFIG"], "w").write(json.dumps({"live_sending_approved": False, "base_url": "https://blackout.network"}))
import newsletter as N, story_report as SR

AT = datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc)  # Dec 4 2026, 7:00 PM ET
SCHEMA = """CREATE TABLE alerts(id TEXT PRIMARY KEY, source TEXT, family TEXT, title TEXT, category TEXT, source_url TEXT, event_time TEXT, lat REAL, lon REAL, location TEXT, base INTEGER, official INTEGER, extra TEXT, first_seen TEXT, last_seen TEXT, cluster_id TEXT);
CREATE TABLE clusters(cluster_id TEXT PRIMARY KEY, title TEXT, category TEXT, location TEXT, lat REAL, lon REAL, event_time TEXT, first_seen TEXT, updated TEXT, score INTEGER, confidence TEXT, n_items INTEGER, n_families INTEGER, families TEXT, links TEXT, watchlist INTEGER, brief TEXT, high_at TEXT, rising INTEGER, mentions_3h INTEGER, eff_families INTEGER, rank INTEGER, pushed_at TEXT);
CREATE TABLE scans(id INTEGER PRIMARY KEY, started TEXT, finished TEXT, trigger TEXT, fetched INTEGER, new_items INTEGER, ok_sources INTEGER, failed_sources INTEGER, error TEXT);"""
TOPICS = [
    "Russia strikes Kharkiv bus station, killing six civilians",
    "Israel and Hezbollah trade fire along the Lebanon border",
    "Ukraine hits a Russian oil refinery with drones",
    "Iran seizes a tanker in the Strait of Hormuz",
    "NATO weighs a response to missile incursions over Poland",
    "Sudan army and RSF clash near El Obeid, dozens killed",
    "North Korea fires a ballistic missile toward the Sea of Japan",
    "Myanmar junta airstrike kills civilians in Sagaing",
    "Taiwan reports Chinese warships circling the island",
    "Houthi missile debris injures four in Riyadh",
]
def iso(d): return d.strftime("%Y-%m-%dT%H:%M:%SZ")


class SevenFloor(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(prefix="nlfloor_"); self.src = os.path.join(d, "src.db"); self.nl = os.path.join(d, "nl.db")
        self.p = mock.patch.dict(N.P, {"src": self.src, "db": self.nl, "log": os.path.join(d, "nl.log")}); self.p.start()
        self.patches = [mock.patch("newsletter_wx.for_sub", lambda sub, c=None: None), mock.patch("newsletter.print", create=True),
                        mock.patch.dict(os.environ, {"NEWSLETTER_ANALYSIS_JSON": os.path.join(d, "none.json")})]
        for p_ in self.patches: p_.start()
        c = sqlite3.connect(self.src); c.executescript(SCHEMA); self.c = c
    def tearDown(self):
        self.c.close(); self.p.stop()
        for p_ in self.patches: p_.stop()
    def add(self, i, title, rank, eff=3, hours_ago=6):
        t = iso(AT - timedelta(hours=hours_ago)); cid = f"f{i:03d}"
        self.c.execute("INSERT INTO clusters(cluster_id,title,category,location,lat,lon,event_time,first_seen,updated,score,confidence,n_items,n_families,families,links,watchlist,brief,high_at,rising,mentions_3h,eff_families,rank) "
                       "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (cid, title, "war/conflict", "Somewhere", None, None, t, t, t, 50, "", 4, eff, "[]", "[]", 0, "", t, 0, 0, eff, rank))
        self.c.commit(); return cid
    def build(self, reports=None, sub=None):
        sub = sub or {"id": None, "frequency": "twice", "interests": '["all"]'}
        with mock.patch.object(SR, "reports", lambda: reports or {"notes": {}, "alias": {}, "newsletter_hold": []}):
            return N.build_issue(sub, at=AT, slot="evening", c=N.cfg())

    def test_rank1_wire_stories_still_reach_seven(self):
        # nothing at rank 2+: the new 9c/10 stages must pull rank 1 stories rather than send a short brief
        ids = [self.add(i, t, 1, eff=1) for i, t in enumerate(TOPICS)]
        iss = self.build()
        self.assertGreaterEqual(N.brief_story_count(iss), 7, f"brief carried only {N.brief_story_count(iss)} stories")
        self.assertFalse(iss.get("quiet"))
        shown = {it["cluster_id"] for sec in ("main", "notable", "politics", "updates", "near", "follow") for it in iss.get(sec) or []}
        self.assertTrue(shown & set(ids))

    def test_prefers_rank3_before_rank1(self):
        hi = [self.add(200 + i, t, 3, eff=2) for i, t in enumerate(TOPICS[:3])]
        lo = [self.add(i, t, 1, eff=1) for i, t in enumerate(TOPICS[3:])]
        iss = self.build()
        ids = [it["cluster_id"] for sec in ("main", "notable", "politics") for it in iss.get(sec) or []]
        self.assertGreaterEqual(len(set(ids)), 7)
        for h in hi:
            self.assertIn(h, ids)

    def test_empty_wire_is_blocked_by_qa_gate(self):
        iss = self.build()
        self.assertLess(N.brief_story_count(iss), 7)
        blocks = N.brief_floor_blockers(iss, N.cfg())
        self.assertTrue(blocks)
        self.assertTrue(any("floor is 7" in b or "quiet filler" in b for b in blocks))
        r = N.qa_gate(iss, "Evening Brief, Dec 4: Here's what matters right now", "<p>x</p>", "x", N.cfg())
        self.assertFalse(r["ok"])
        self.assertTrue(any("floor is 7" in b or "quiet filler" in b for b in r["blockers"]))

    def test_seven_story_issue_is_not_blocked_by_the_floor(self):
        ids = [self.add(i, t, 3, eff=3) for i, t in enumerate(TOPICS)]
        notes = {"notes": {c: {"what_happened": "Something happened today.", "generated_at": iso(AT - timedelta(hours=2)), "headline": f"Note for {c}"} for c in ids},
                 "alias": {}, "newsletter_hold": []}
        iss = self.build(notes)
        self.assertGreaterEqual(N.brief_story_count(iss), 7)
        self.assertEqual(N.brief_floor_blockers(iss, N.cfg()), [])

    def test_floor_can_be_disabled_for_strict_gate_tests(self):
        iss = {"slot": "evening", "quiet": True, "main": [], "notable": [], "updates": [], "follow": [], "politics": [], "near": [], "featured": []}
        self.assertEqual(N.brief_floor_blockers(iss, dict(N.cfg(), min_brief_stories=0)), [])
        self.assertTrue(N.brief_floor_blockers(iss, N.cfg()))

    def test_breaking_alerts_are_not_held_to_the_seven_floor(self):
        iss = {"slot": "breaking", "quiet": False, "main": [{"cluster_id": "x", "title": "A"}], "notable": [], "updates": [], "follow": [], "politics": [], "near": [], "featured": []}
        self.assertEqual(N.brief_floor_blockers(iss, N.cfg()), [])


class FeedForTypes(unittest.TestCase):
    def test_string_lat_lon_and_bbox_do_not_raise(self):
        import crime
        feed = {"id": "orlando", "city": "Orlando", "lat": "28.54", "lon": "-81.38",
                "bbox": ["-81.6", "28.3", "-81.1", "28.8"]}
        with mock.patch.object(crime, "feeds", lambda: [feed]):
            got = crime.feed_for("28.54", "-81.38")
        self.assertIs(got, feed)

    def test_garbage_coords_return_none(self):
        import crime
        with mock.patch.object(crime, "feeds", lambda: [{"id": "x", "lat": 1, "lon": 2, "bbox": [0, 0, 1, 1]}]):
            self.assertIsNone(crime.feed_for("not-a-lat", "0"))
            self.assertIsNone(crime.feed_for(None, 0))


if __name__ == "__main__":
    unittest.main()
