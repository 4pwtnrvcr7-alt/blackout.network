"""Dec 3 2026 7 PM Evening Brief (Matt t456u/t457u): the top section said 'nothing new passed our brief gate' on a day with 1,000+ stories.
Rules locked here: every Morning/Evening build carries >= 7 new stories (gate relaxed in stages, never a repeat, no 'quiet window' copy);
the weather strip's NOW label never collides with an hour label at any hour of day; a crime card names the county the story names.
Run: cd app && NEWSLETTER_NO_WORKER=1 python3 -m unittest tests.test_nl_dec3_min7 -v"""
import json, os, sqlite3, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_TMP = tempfile.mkdtemp(prefix="nlmin7_")
for _k, _v in {"NEWSLETTER_DB": "nl.db", "NEWSLETTER_SRC_DB": "src.db", "NEWSLETTER_CONFIG": "nl_config.json", "NEWSLETTER_OUTBOX": "outbox",
               "NEWSLETTER_ENV": "creds/newsletter.env", "NEWSLETTER_PASSFILE": "PASS.txt", "NEWSLETTER_LOG": "nl.log", "NEWSLETTER_BO_CONFIG": "bo.json"}.items():
    os.environ.setdefault(_k, os.path.join(_TMP, _v))
os.environ["NEWSLETTER_NO_WORKER"] = "1"; os.environ["NEWSLETTER_SECRET"] = "x" * 40
os.makedirs(os.path.dirname(os.environ["NEWSLETTER_ENV"]), exist_ok=True)
if not os.path.exists(os.environ["NEWSLETTER_CONFIG"]):
    open(os.environ["NEWSLETTER_CONFIG"], "w").write(json.dumps({"live_sending_approved": False, "base_url": "https://blackout.network"}))
import newsletter as N, newsletter_v4 as V4, newsletter_wx as X, nlwx, crime_news as CN, story_report as SR
from tests.test_newsletter_v5_weather_crime import wx

V4.LOG = os.path.join(_TMP, "nl_image_log_test.json")   # never touch the box image log
AT = datetime(2026, 12, 4, 0, 0, tzinfo=timezone.utc)   # Dec 3 2026, 7:00 PM ET
SCHEMA = """CREATE TABLE alerts(id TEXT PRIMARY KEY, source TEXT, family TEXT, title TEXT, category TEXT, source_url TEXT, event_time TEXT, lat REAL, lon REAL, location TEXT, base INTEGER, official INTEGER, extra TEXT, first_seen TEXT, last_seen TEXT, cluster_id TEXT);
CREATE TABLE clusters(cluster_id TEXT PRIMARY KEY, title TEXT, category TEXT, location TEXT, lat REAL, lon REAL, event_time TEXT, first_seen TEXT, updated TEXT, score INTEGER, confidence TEXT, n_items INTEGER, n_families INTEGER, families TEXT, links TEXT, watchlist INTEGER, brief TEXT, high_at TEXT, rising INTEGER, mentions_3h INTEGER, eff_families INTEGER, rank INTEGER, pushed_at TEXT);
CREATE TABLE scans(id INTEGER PRIMARY KEY, started TEXT, finished TEXT, trigger TEXT, fetched INTEGER, new_items INTEGER, ok_sources INTEGER, failed_sources INTEGER, error TEXT);"""
TOPICS = ["Russia strikes Kharkiv bus station, killing six civilians", "Israel and Hezbollah trade fire along the Lebanon border",
          "Ukraine hits a Russian oil refinery with drones", "Iran seizes a tanker in the Strait of Hormuz", "NATO weighs a response to missile incursions over Poland",
          "Sudan army and RSF clash near El Obeid, dozens killed", "North Korea fires a ballistic missile toward the Sea of Japan",
          "Myanmar junta airstrike kills civilians in Sagaing", "Taiwan reports Chinese warships circling the island", "Houthi missile debris injures four in Riyadh",
          "Ebola deaths top 6,000 in DR Congo as vaccine trial widens", "Cholera outbreak spreads across Haiti's capital"]
def iso(d): return d.strftime("%Y-%m-%dT%H:%M:%SZ")

class MinSeven(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(prefix="nlmin7_"); self.src = os.path.join(d, "src.db"); self.nl = os.path.join(d, "nl.db")
        self.p = mock.patch.dict(N.P, {"src": self.src, "db": self.nl, "log": os.path.join(d, "nl.log")}); self.p.start()
        self.patches = [mock.patch("newsletter_wx.for_sub", lambda sub, c=None: None), mock.patch("newsletter.print", create=True),
                        mock.patch.dict(os.environ, {"NEWSLETTER_ANALYSIS_JSON": os.path.join(d, "none.json")})]
        for p_ in self.patches: p_.start()
        c = sqlite3.connect(self.src); c.executescript(SCHEMA); self.c = c
    def tearDown(self):
        self.c.close(); self.p.stop()
        for p_ in self.patches: p_.stop()
    def add(self, i, title, rank, eff=3, hours_ago=6):
        t = iso(AT - timedelta(hours=hours_ago)); cid = f"c{i:03d}"
        self.c.execute("INSERT INTO clusters(cluster_id,title,category,location,lat,lon,event_time,first_seen,updated,score,confidence,n_items,n_families,families,links,watchlist,brief,high_at,rising,mentions_3h,eff_families,rank) "
                       "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (cid, title, "war/conflict", "Somewhere", None, None, t, t, t, 50, "", 4, eff, "[]", "[]", 0, "", t, 0, 0, eff, rank))
        self.c.commit(); return cid
    def reports(self, cids, hours_ago=2):
        g = (AT - timedelta(hours=hours_ago)).isoformat()
        return {"notes": {c: {"what_happened": "Something happened today.", "generated_at": g, "headline": f"Note for {c}"} for c in cids}, "alias": {}, "newsletter_hold": []}
    def build(self, reports, sub=None, hist=None):
        sub = sub or {"id": None, "frequency": "twice", "interests": '["all"]'}
        with mock.patch.object(SR, "reports", lambda: reports):
            if hist is not None: 
                with mock.patch.object(N, "_history", lambda sid, at, c: hist):
                    return N.build_issue(sub, at=AT, slot="evening", c=N.cfg())
            return N.build_issue(sub, at=AT, slot="evening", c=N.cfg())

    def test_thin_day_with_only_low_rank_stories_still_gets_seven(self):
        # Dec 3 shape: nothing at rank 5+, a dozen rank 2-3 stories, all with a story-page brief
        ids = [self.add(i, t, 3 if i % 2 else 2) for i, t in enumerate(TOPICS)]
        iss = self.build(self.reports(ids))
        self.assertGreaterEqual(N.brief_story_count(iss), 7, f"brief carried only {N.brief_story_count(iss)} stories")
        self.assertTrue(iss.get("top_fallback"))
    def test_strict_rank5_stories_come_first(self):
        hi = [self.add(100 + i, t, 5, eff=3) for i, t in enumerate(TOPICS[:3])]
        lo = [self.add(i, t, 3) for i, t in enumerate(TOPICS[3:])]
        iss = self.build(self.reports(hi + lo))
        ids = [it["cluster_id"] for sec in ("main", "notable", "politics") for it in iss.get(sec) or []]
        self.assertGreaterEqual(len(set(ids)), 7)
        for h in hi: self.assertIn(h, ids)
    def test_stories_older_than_24h_never_fill_the_floor(self):
        # Dec 5 2026 (Matt, "crime story was old"): the source's own date must be new. 40-48 h old stories are never pulled in to reach 7; the QA gate blocks the send instead.
        ids = [self.add(i, t, 3, hours_ago=40 + i) for i, t in enumerate(TOPICS[:9])]
        iss = self.build(self.reports(ids, hours_ago=1))
        self.assertLess(N.brief_story_count(iss), 7)
        self.assertTrue(N.brief_floor_blockers(iss, N.cfg()))
        for sec in ("main", "notable", "politics", "updates", "developing"):
            for it in iss.get(sec) or []: self.assertLessEqual((AT - N._event_time(it)).total_seconds() / 3600, 24, it["cluster_id"])
    def test_never_repeats_what_the_reader_already_got(self):
        ids = [self.add(i, t, 3) for i, t in enumerate(TOPICS)]
        sent = {ids[0]: {"sent_at": AT - timedelta(hours=12), "rank": 3, "kind": "issue", "section": "main"},
                ids[1]: {"sent_at": AT - timedelta(hours=12), "rank": 3, "kind": "issue", "section": "main"}}
        iss = self.build(self.reports(ids), hist=(sent, [N.norm_title(TOPICS[0]), N.norm_title(TOPICS[1])]))
        shown = {it["cluster_id"] for sec in ("main", "notable", "politics", "updates", "near") for it in iss.get(sec) or []}
        self.assertGreaterEqual(N.brief_story_count(iss), 7)
        self.assertFalse(shown & {ids[0], ids[1]}, "a story the reader already got came back as new")
    def test_morning_slot_also_gets_seven(self):
        ids = [self.add(i, t, 3) for i, t in enumerate(TOPICS)]
        with mock.patch.object(SR, "reports", lambda: self.reports(ids)):
            iss = N.build_issue({"id": None, "frequency": "twice", "interests": '["all"]'}, at=AT, slot="morning", c=N.cfg())
        self.assertGreaterEqual(N.brief_story_count(iss), 7)
    def test_rendered_brief_lists_seven_and_has_no_quiet_copy(self):
        ids = [self.add(i, t, 3) for i, t in enumerate(TOPICS)]
        iss = self.build(self.reports(ids))
        L = {"unsubscribe": "https://blackout.network/newsletter", "manage": "https://blackout.network/newsletter", "categories": "https://blackout.network/newsletter",
             "sources": "https://blackout.network/newsletter", "scoring": "https://blackout.network/wire", "site": "https://blackout.network/#wire", "_row": None}
        subj, html_, text = N.render(iss, L, N.cfg())
        for bad in ("quiet window", "brief gate", "nothing new", "No new story has ranked"):
            self.assertNotIn(bad.lower(), (html_ + text).lower())
        self.assertGreaterEqual(html_.count("/wire/c0"), 7)
        import re
        top = html_.split("RIGHT NOW", 1)[1].split("</table>", 1)[0]
        self.assertGreaterEqual(len(re.findall(r'>\d+\. ', top)), 7)   # the numbered top list itself carries 7+ linked stories
    def test_no_template_links_to_a_retired_route(self):
        """Every own-site href in the v4, v2 and v1 layouts must be live, not a 410 (Dec 3 2026: the crime button and the v2 SpaceX link pointed at retired routes)."""
        import re, html as H, urllib.parse as UP, deactivated as D
        ids = [self.add(i, t, 3) for i, t in enumerate(TOPICS)]
        iss = self.build(self.reports(ids))
        L = {"unsubscribe": "https://blackout.network/newsletter/unsubscribe?token=t", "manage": "https://blackout.network/newsletter/manage?token=t", "categories": "https://blackout.network/newsletter/manage?token=t",
             "sources": "https://blackout.network/newsletter/sources?token=t", "scoring": "https://blackout.network/wire", "site": "https://blackout.network/#wire", "_row": None}
        bad = []
        for tpl in ("v4", "v2", "v1"):
            subj, html_, text = N.render(iss, L, dict(N.cfg(), template=tpl))
            for u in re.findall(r'href=["\']([^"\']+)["\']', html_) + re.findall(r'https?://[^\s<>")]+', text):
                u = H.unescape(u); pu = UP.urlparse(u)
                if pu.netloc not in ("blackout.network", "www.blackout.network"): continue
                if D.gone(pu.path or "/", pu.query): bad.append((tpl, u))
        self.assertEqual(bad, [])
    def test_a_build_with_nothing_at_all_has_no_quiet_copy_either(self):
        iss = self.build({"notes": {}, "alias": {}, "newsletter_hold": []})
        L = {"unsubscribe": "https://blackout.network/newsletter", "manage": "https://blackout.network/newsletter", "categories": "https://blackout.network/newsletter",
             "sources": "https://blackout.network/newsletter", "scoring": "https://blackout.network/wire", "site": "https://blackout.network/#wire", "_row": None}
        subj, html_, text = N.render(iss, L, N.cfg())
        self.assertNotIn("quiet window", html_.lower()); self.assertNotIn("brief gate", html_.lower())
    def test_default_config_requires_seven(self):
        self.assertEqual(N.DEFAULTS["min_brief_stories"], 7)

class LocalWarning(unittest.TestCase):
    def test_active_local_flood_warning_is_in_the_top_section(self):
        now = datetime.now(timezone.utc)
        a = {"event": "Flood Warning", "onset": now.isoformat(), "until": (now + timedelta(hours=14)).isoformat(), "red": False, "storm": True}
        rows = V4._local_warning_top({"weather": wx(alerts=[a])}, {"base_url": "https://blackout.network"})
        self.assertEqual(len(rows), 1); self.assertIn("Flood Warning", rows[0]); self.assertIn("Sanford, FL 32771", rows[0]); self.assertIn("NEAR YOU NOW", rows[0])
    def test_nothing_when_clear_or_not_local(self):
        self.assertEqual(V4._local_warning_top({"weather": wx()}, {}), [])
        self.assertEqual(V4._local_warning_top({"weather": {"scope": "national"}}, {}), [])

class WeatherAxis(unittest.TestCase):
    def test_now_never_touches_an_hour_label_at_any_hour(self):
        for n in (24, 12):
            for h0 in range(24):
                labs = nlwx.axis_labels(h0, n, 44, (nlwx.W - 88) / n, nlwx.W - 44)
                boxes = []
                for lab, x, anc, w in labs:
                    wid = nlwx.font("b" if w == "b" else "m", 38).getlength(lab)
                    boxes.append((x, x + wid) if anc == "lm" else (x - wid / 2, x + wid / 2))
                self.assertEqual(labs[0][0], "NOW")
                for (a0, a1), (b0, b1) in zip(boxes, boxes[1:]):
                    self.assertGreaterEqual(b0 - a1, nlwx.AXIS_GAP - 0.01, (h0, n, labs))
                self.assertGreaterEqual(boxes[0][0], 0); self.assertLessEqual(boxes[-1][1], nlwx.W)
    def test_labels_stay_readable_when_scaled_to_a_390px_phone(self):
        # the 1200 px strip is shown at 342 px wide on a 390 px phone (scale 0.285): the gap between NOW and the next label must stay >= 5 px
        self.assertGreaterEqual(nlwx.AXIS_GAP * 342 / nlwx.W, 5)
    def test_dec3_hour_renders(self):
        hours = [[70 + (i % 5), 90, 5, 8, 30 if i < 14 else 5, 0 if (19 + i) % 24 in (19, 20, 21, 22, 23, 0, 1, 2, 3, 4, 5, 6) else 1] for i in range(24)]
        png = nlwx.render({"t0": int(AT.timestamp()), "tz": -300, "z": "EST", "h": hours, "al": [[0, 14, 0, "Flood Warning"]]})
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")

class CrimeCounty(unittest.TestCase):
    AREA = CN.area_for({"cc": "US", "kind": "zip", "st": "FL", "fips": "12117", "label": "Sanford, FL 32771", "city": "Sanford"}, "Seminole County")
    T = "Ormond Beach woman arrested for striking deputy and spitting at another"
    def test_incident_county_is_the_one_the_story_names_not_the_hometown(self):
        # Dec 1 arrest: an Ormond Beach (Volusia) woman, but the incident was at a Lake Mary restaurant / hospital with Seminole County deputies
        self.assertEqual(CN.incident_county(self.T, "A 27-year-old Ormond Beach woman was arrested Tuesday night after an incident involving Seminole County deputies.", self.AREA), "Seminole County")
        self.assertEqual(CN.incident_county(self.T, "SEMINOLE COUNTY, Fla. — A 27-year-old Ormond Beach woman was arrested", self.AREA), "Seminole County")
        self.assertIsNone(CN.incident_county(self.T, "", self.AREA))   # hometown alone says nothing about where it happened
    def test_ormond_beach_is_volusia(self):
        self.assertEqual(CN.incident_county("Man shot in Ormond Beach", "", self.AREA), "Volusia County")
        self.assertEqual(CN.incident_county("Ormond Beach man arrested after Daytona Beach shooting", "", self.AREA), "Volusia County")
        self.assertEqual(CN.incident_county("Deputies investigate", "VOLUSIA COUNTY, Fla. — a man was found", self.AREA), "Volusia County")
    def test_county_level_match_reads_as_the_county(self):
        self.assertEqual(CN.place_label("Seminole deputies", "Seminole County", self.AREA), "Seminole County")
        self.assertEqual(CN.place_label("Sanford police", None, self.AREA), "Sanford")
        self.assertEqual(CN.place_label("Sanford", "Seminole County", self.AREA), "Sanford")
    def _run(self, rows):
        with mock.patch.object(CN, "_gnews", lambda q, days=7: list(rows)), mock.patch.object(CN, "_get", side_effect=OSError("offline")), \
             mock.patch.object(CN, "_direct_url", lambda u: u), mock.patch.dict(CN.PARSERS, {"scso": lambda u: [], "scso_list": lambda u: []}):
            return CN._collect(self.AREA)[0]
    def _row(self, title, desc, host="wftv.com"):
        return {"title": title, "url": f"https://www.{host}/news/x", "when": datetime.now(timezone.utc) - timedelta(hours=10), "desc": desc, "src_name": "WFTV Channel 9",
                "src_url": f"https://www.{host}", "via": ""}
    def test_card_label_for_the_ormond_beach_story_is_seminole_county(self):
        out = self._run([self._row(self.T, "A 27-year-old Ormond Beach woman was arrested Tuesday night after an incident involving Seminole County deputies.")])
        self.assertEqual([x["place"] for x in out], ["Seminole County"]); self.assertEqual(out[0]["county"], "Seminole County")
    def test_story_placed_in_another_county_is_not_shown_as_seminole(self):
        out = self._run([self._row("Sanford man charged in crash", "VOLUSIA COUNTY, Fla. — A Sanford man was charged after a Daytona Beach crash, Volusia County deputies said, arrested and charged.")])
        self.assertEqual(out, [])

if __name__ == "__main__":
    unittest.main()
