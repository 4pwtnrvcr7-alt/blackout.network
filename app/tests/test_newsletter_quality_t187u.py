"""Matt t187u (Dec 1 2026, 7 PM ET Evening Brief for Sanford, FL 32771): four content bugs, one test class each.
  1. Two Ebola-in-DR-Congo cards (Rank 7 update + Rank 4) in one issue           -> one card (same named outbreak, whole issue)
  2. Rank 2-3 filler pulled in by the analyst notes, ranks out of order           -> brief_min_rank floor + strict rank order
  3. "Elsewhere in the US" Winter Storm Warning with no state                     -> states from NWS UGC/SAME codes, else skipped
  4. "Crime near you" items from Nov 9-22 in the Dec 1 brief                      -> 72 h window, section left out when none
Offline: temp databases, mocked NWS and crime lookups, no network, no send, no worker."""
import os, sys, json, sqlite3, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
os.environ["NEWSLETTER_NO_WORKER"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import event_dedupe as ED

UTC = timezone.utc
ET5 = timezone(timedelta(hours=-5))
AT = datetime(2026, 12, 2, 0, 0, tzinfo=UTC)          # Dec 1 2026, 7 PM ET (the brief Matt reviewed)
TMP = tempfile.mkdtemp(prefix="nl_t187u_")

EBOLA7 = ("eeeeeeeeeeeeee07", "Ebola deaths top 6,000 in DR Congo as vaccine enters new phase of testing", "disease", "DR Congo", 7, 20)   # Dec 2: was 5 * 24; a multi-day-old event no longer reaches a brief (story_max_age_hours 36)
EBOLA4 = ("eeeeeeeeeeeeee04", "Congo's Bundibugyo Ebola outbreak passes 12,000 confirmed cases and 6,000 deaths as vaccine trials begin",
          "disease", "Democratic Republic of the Congo", 4, 2)
KYIV6 = ("eeeeeeeeeeeeee61", "Russia keeps hitting Kyiv with combined bomber, ballistic missile and drone strikes", "war/conflict", "Kyiv, Ukraine", 6, 3)
HOUTHI6 = ("eeeeeeeeeeeeee62", "The Houthis widen their missile attacks on Saudi Arabia, from Red Sea ports to Riyadh", "war/conflict", "Riyadh, Saudi Arabia", 6, 1)
POLAND3 = ("eeeeeeeeeeeeee31", "Poland asks NATO to consider shooting down Russian missiles over Ukraine", "war/conflict", "Warsaw, Poland", 3, 4)
GRAIN2 = ("eeeeeeeeeeeeee21", "Ukraine offers a Black Sea ceasefire to save grain exports", "war/conflict", "Odesa, Ukraine", 2, 4)
HWANG3 = ("eeeeeeeeeeeeee32", "South Korea's special counsel seeks 10 years in prison for former prime minister Hwang Kyo-ahn", "political", "Seoul, South Korea", 3, 4)
ALL = [EBOLA7, EBOLA4, KYIV6, HOUTHI6, POLAND3, GRAIN2, HWANG3]
NOTED = [EBOLA4, POLAND3, GRAIN2, HWANG3]   # the desk notes listed these; they skipped every rank check before the fix
REPORTS = {"notes": {s[0]: {"what_happened": "Sourced brief text for the test story."} for s in ALL},
           "people": {"profiles": {}, "story_people": {}, "lead": {}, "places": {}, "country_alias": {}}, "images": {}, "shares": {}}


def _src(path, rows):
    k = sqlite3.connect(path)
    k.executescript("""CREATE TABLE IF NOT EXISTS alerts(id TEXT PRIMARY KEY, source TEXT, family TEXT, title TEXT, category TEXT, source_url TEXT, event_time TEXT, lat REAL, lon REAL, location TEXT, base INTEGER, official INTEGER, extra TEXT, first_seen TEXT, last_seen TEXT, cluster_id TEXT);
    CREATE TABLE IF NOT EXISTS clusters(cluster_id TEXT PRIMARY KEY, title TEXT, category TEXT, location TEXT, lat REAL, lon REAL, event_time TEXT, first_seen TEXT, updated TEXT, score INTEGER, confidence TEXT, n_items INTEGER, n_families INTEGER, families TEXT, links TEXT, watchlist INTEGER, brief TEXT, high_at TEXT, rising INTEGER, mentions_3h INTEGER, eff_families INTEGER, rank INTEGER, pushed_at TEXT);
    CREATE TABLE IF NOT EXISTS scans(id INTEGER PRIMARY KEY, started TEXT, finished TEXT, trigger TEXT, fetched INTEGER, new_items INTEGER, ok_sources INTEGER, failed_sources INTEGER, error TEXT);
    DELETE FROM clusters; DELETE FROM alerts;""")
    z = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
    for cid, title, cat, loc, rk, ev_h, *rest in rows:
        seen = z(AT - timedelta(hours=2)); ev = z(AT - timedelta(hours=ev_h))
        lat, lon = (rest[0] if rest else (None, None))
        fams = ["Reuters", "AP", "BBC"]
        k.execute("INSERT INTO clusters(cluster_id,title,category,location,lat,lon,event_time,first_seen,updated,score,confidence,n_items,n_families,families,links,watchlist,brief,eff_families,rank,high_at) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (cid, title, cat, loc, lat, lon, ev, seen, seen, rk * 10, "high", 6, 3, json.dumps(fams), "[]", 0, title + ".", 3, rk, seen))
        for i, f in enumerate(fams):
            k.execute("INSERT INTO alerts(id,source,family,title,category,source_url,event_time,location,base,official,first_seen,last_seen,cluster_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (f"{cid}-{i}", f, f, title, cat, f"https://example.org/{cid}/{i}", ev, loc, 5, 1 if i == 0 else 0, seen, seen, cid))
    k.commit(); k.close()


class _NL(unittest.TestCase):
    OWN_P = {"db": "nl.db", "src": "src.db", "outbox": "outbox", "cfg": "newsletter_config.json", "env": "nl.env", "pass": "pass.txt"}

    @classmethod
    def setUpClass(cls):
        import newsletter as N, story_report as SR
        cls.N, cls.SR = N, SR
        open(os.path.join(TMP, "nl.env"), "w").write("NEWSLETTER_SENDER=preview\n")
        json.dump(REPORTS, open(os.path.join(TMP, "reports.json"), "w"))
        json.dump({"base_url": "https://blackout.network", "watchlist_enabled": False}, open(os.path.join(TMP, "newsletter_config.json"), "w"))
        notes = {"generated_at": (AT - timedelta(hours=1)).isoformat(), "lead": "",
                 "items": {s[0]: {"headline": s[1], "what_happened": "Sourced brief text."} for s in NOTED}}
        json.dump(notes, open(os.path.join(TMP, "notes.json"), "w"))
        cls._env = {k: os.environ.get(k) for k in ("NEWSLETTER_ANALYSIS_JSON", "BN_NL_V2")}
        os.environ["NEWSLETTER_ANALYSIS_JSON"] = os.path.join(TMP, "notes.json"); os.environ.pop("BN_NL_V2", None)
        cls._P = dict(N.P); cls._sr = SR.REPORTS
        N.P.update({k: os.path.join(TMP, v) for k, v in cls.OWN_P.items()})
        SR.REPORTS = os.path.join(TMP, "reports.json"); SR._RC.update(mt=None, v={}); N._INIT.clear()

    @classmethod
    def tearDownClass(cls):
        N, SR = cls.N, cls.SR
        for k, v in cls._env.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
        N.P.clear(); N.P.update(cls._P); N._INIT.clear(); SR.REPORTS = cls._sr; SR._RC.update(mt=None, v={})

    def _issue(self, rows=ALL, sub=None):
        _src(self.N.P["src"], rows)
        with mock.patch("newsletter_wx.for_sub", return_value=None):
            return self.N.build_issue(sub or {"id": None, "frequency": "twice", "interests": '["all"]'}, at=AT, since=AT - timedelta(hours=12), slot="evening", c=dict(self.N.cfg(), min_brief_stories=0))   # these tests pin the STRICT gates; the 7-story floor has its own tests (test_nl_dec3_min7)

    @staticmethod
    def _cards(issue):
        return [it for sec in ("near", "main", "politics", "follow", "updates", "notable", "developing") for it in issue.get(sec) or []]


# ---------------------------------------------------------------- 1. dedupe
class Dedupe(_NL):
    def test_matcher_same_outbreak_across_days_and_spellings(self):
        a = {"title": EBOLA7[1], "where": EBOLA7[3], "when": AT - timedelta(days=5)}
        b = {"title": EBOLA4[1], "where": EBOLA4[3], "when": AT}
        self.assertEqual(ED.canon_place("Democratic Republic of the Congo"), ED.canon_place("DR Congo"))
        self.assertEqual(ED.hazards(b["title"]), {"ebola"})                       # "Bundibugyo ... Ebola" is the Ebola outbreak
        self.assertIsNone(ED.same_event(a, b))                                     # the shared 48 h default (home feed) is unchanged
        self.assertIn("ebola", ED.same_event(a, b, hazard_window_h=30 * 24) or "")  # one issue: one outbreak = one card
        c = {"title": "Ebola case confirmed in Uganda's Kampala", "where": "Kampala, Uganda", "when": AT}
        self.assertIsNone(ED.same_event(a, c, hazard_window_h=30 * 24))             # a different country is a different story

    def test_issue_keeps_rank7_and_folds_rank4(self):
        issue = self._issue()
        ids = [it["cluster_id"] for it in self._cards(issue)]
        self.assertIn(EBOLA7[0], ids); self.assertNotIn(EBOLA4[0], ids)
        self.assertEqual(sum(1 for it in self._cards(issue) if "Ebola" in (it.get("title") or "")), 1)
        self.assertEqual(self.N.same_event_pairs(issue), [])                        # the QA gate sees no duplicate either


# ---------------------------------------------------------------- 2. rank floor + order
class RankFloorAndOrder(_NL):
    def test_noted_filler_is_dropped_and_sections_sort_by_rank(self):
        issue = self._issue()
        ranks = [int(it["rank"]) for it in self._cards(issue) if it.get("rank") is not None]
        self.assertTrue(ranks and min(ranks) >= 5, ranks)
        for cid in (POLAND3[0], GRAIN2[0], HWANG3[0]):
            self.assertNotIn(cid, [it["cluster_id"] for it in self._cards(issue)])
        gone = {c for _, c, _ in issue["floored"]} | {c for _, c, _ in issue.get("stale") or []}   # floored by rank, or already out as not new (Dec 5 24 h gate)
        self.assertIn(POLAND3[0], gone, (issue["floored"], issue.get("stale")))   # (Hwang may go earlier, story gates)
        for sec in ("main", "politics", "notable", "updates", "developing"):
            rs = [it["rank"] for it in issue.get(sec) or []]
            self.assertEqual(rs, sorted(rs, reverse=True), sec)

    def test_floor_rules(self):
        N = self.N
        it = lambda cid, rk, **k: dict({"cluster_id": cid, "rank": rk, "title": cid}, **k)
        issue = {"main": [it("a", 7), it("b", 4), it("c", 6), it("d", 3), it("e", None)], "politics": [it("f", 3)],
                 "notable": [it("g", 2, followed=True)], "near": [it("h", 4), it("i", 3)], "updates": [], "follow": [], "developing": []}
        N.apply_rank_floor(issue, {"brief_min_rank": 5, "near_min_rank": 4})
        self.assertEqual([x["cluster_id"] for x in issue["main"]], ["a", "c", "e"])   # unranked note-only card stays
        self.assertEqual(issue["politics"], [])
        self.assertEqual([x["cluster_id"] for x in issue["notable"]], ["g"])          # a story the reader follows stays
        self.assertEqual([x["cluster_id"] for x in issue["near"]], ["h"])

    def test_thin_window_backfills_rank4_only_never_rank2_3(self):
        it = lambda cid, rk: {"cluster_id": cid, "rank": rk, "title": cid}
        issue = {"main": [it("k6", 6), it("h6", 6), it("p3", 3), it("g2", 2), it("e4", 4)], "politics": [it("s3", 3)], "notable": [], "updates": [], "developing": []}
        self.N.apply_rank_floor(issue, {"brief_min_rank": 5, "brief_backfill_rank": 4, "min_main_items": 3})
        self.assertEqual(sorted(x["cluster_id"] for x in issue["main"]), ["e4", "h6", "k6"])
        self.assertEqual(issue["politics"], [])
        self.assertEqual(sorted(c for _, c, _ in issue["floored"]), ["g2", "p3", "s3"])
        full = {"main": [it("a7", 7), it("b6", 6), it("c5", 5), it("d4", 4)], "notable": []}
        self.N.apply_rank_floor(full, {"brief_min_rank": 5, "brief_backfill_rank": 4, "min_main_items": 3})
        self.assertEqual([x["cluster_id"] for x in full["main"]], ["a7", "b6", "c5"])   # enough cards: Rank 4 stays out

    def test_sort_sections_is_strict_rank_then_newest(self):
        t = lambda h: AT - timedelta(hours=h)
        issue = {"main": [{"cluster_id": c, "rank": r, "title": c, "when": t(h)} for c, r, h in
                          (("a", 7, 5), ("b", 4, 1), ("c", 6, 9), ("d", 6, 2), ("e", 3, 1), ("f", 2, 1), ("g", 3, 7))]}
        self.N.sort_sections(issue)
        self.assertEqual([x["rank"] for x in issue["main"]], [7, 6, 6, 4, 3, 3, 2])
        self.assertEqual([x["cluster_id"] for x in issue["main"]][1:3], ["d", "c"])   # equal rank: newest first

    def test_strict_order_with_recency_tiebreak_in_rendered_sections(self):
        import newsletter_v2 as V2
        t = lambda h: AT - timedelta(hours=h)
        items = [{"cluster_id": "x7", "rank": 7, "title": "Missile strike on Kyiv", "category": "war/conflict", "when": t(9)},
                 {"cluster_id": "x4", "rank": 4, "title": "Drone strike in Sudan", "category": "war/conflict", "when": t(1)},
                 {"cluster_id": "x6a", "rank": 6, "title": "Missile attack on Riyadh", "category": "war/conflict", "when": t(8)},
                 {"cluster_id": "x6b", "rank": 6, "title": "Artillery shelling in Kherson", "category": "war/conflict", "when": t(2)},
                 {"cluster_id": "x3", "rank": 3, "title": "Troops cross the border", "category": "war/conflict", "when": t(1)}]
        groups = dict(V2.grouped({}, items))
        self.assertEqual([x["cluster_id"] for x in groups["war"]], ["x7", "x6b", "x6a", "x4", "x3"])   # 6s: newest first


# ---------------------------------------------------------------- 3. Elsewhere in the US
def _nws(event, area, ugc=(), same=(), sev="Severe"):
    return {"properties": {"event": event, "areaDesc": area, "severity": sev, "ends": "2026-12-02T19:00:00-05:00",
                           "geocode": {"UGC": list(ugc), "SAME": list(same)}}}

class ElsewhereInTheUS(unittest.TestCase):
    def test_states_from_ugc_same_and_area_text(self):
        import newsletter_wx as X
        self.assertEqual(X.alert_states(_nws("Winter Storm Warning", "Sheep Range; Spring Mountains-Red Rock Canyon", ["NVZ018", "NVZ019"])["properties"]), {"NV"})
        self.assertEqual(X.alert_states(_nws("Flash Flood Warning", "Inyo, CA; Clark, NV", ["CAC027", "NVC003"])["properties"]), {"CA", "NV"})
        self.assertEqual(X.alert_states(_nws("Winter Storm Warning", "Wasatch Mountains", [], ["049035"])["properties"]), {"UT"})
        self.assertEqual(X.alert_states(_nws("Heavy Freezing Spray Warning", "Wales to Cape Espenberg out to 15 NM", ["PKZ807"])["properties"]), set())

    def test_every_listed_alert_names_a_state_and_stateless_ones_are_skipped(self):
        import newsletter_wx as X
        feats = {"features": [_nws("Flash Flood Warning", "Inyo, CA; San Bernardino, CA", ["CAC027", "CAC071"]),
                              _nws("Winter Storm Warning", "Sheep Range; Spring Mountains-Red Rock Canyon", ["NVZ018", "NVZ019"]),
                              _nws("Hurricane Warning", "Coastal waters", ["AMZ555"], sev="Extreme")]}
        with mock.patch.object(X, "_get", return_value=feats), mock.patch.object(X, "_cached", side_effect=lambda k, ttl, fn: fn()):
            out = X._national_alerts()
        ev = {g["event"]: g for g in out}
        self.assertIn("Winter Storm Warning", ev); self.assertEqual(ev["Winter Storm Warning"]["states"], ["NV"])
        self.assertIn("in NV", X.nat_line(ev["Winter Storm Warning"]))
        self.assertNotIn("Hurricane Warning", ev)                                     # marine-only: no state, not listed
        for g in out: self.assertTrue(g["states"], g)


# ---------------------------------------------------------------- 4. Crime near you
STALE = [("15-year-old boy found after being reported missing out of Seminole County, sheriff's office says", "2026-11-22T03:00-05:00"),
         ("Sanford man arrested on 20 counts of possession of CSAM", "2026-11-10T03:00-05:00"),
         ("Seminole judge: Man charged in fatal Casselberry crash violated probation", "2026-11-10T03:00-05:00"),
         ("Geneva man charged with arson and animal cruelty", "2026-11-09T03:00-05:00"),
         ("Woman accused of interfering with deputies during Sanford traffic stop", "2026-11-09T03:00-05:00")]
SUB = {"id": None, "crime_brief": 1, "loc_label": "Sanford, FL 32771", "loc_lat": 28.8, "loc_lon": -81.3, "loc_cc": "US", "loc_kind": "zip"}

def _brief(items):
    return {"label": "Sanford, FL 32771", "url": "https://blackout.network/crime?place=x", "lines": ["County line."], "rates": [],
            "items": [{"title": t, "url": f"https://wftv.example/{i}", "date": d, "place": "Sanford", "source": "WFTV", "earlier": True} for i, (t, d) in enumerate(items)],
            "source": "test"}

class CrimeRecency(_NL):
    def test_nov_9_to_22_items_never_reach_the_dec_1_brief(self):
        N = self.N
        self.assertEqual(N.fresh_crime_items(_brief(STALE)["items"], AT, 72), [])
        _src(N.P["src"], [])
        with mock.patch("crime.brief_for", return_value=_brief(STALE)):
            self.assertIsNone(N._subscriber_crime(SUB, at=AT, c=N.cfg()))            # nothing fresh: section left out

    def test_only_fresh_items_are_kept_newest_first(self):
        N = self.N
        fresh = [("Deputies arrest Sanford man after armed robbery at gas station", "2026-12-01T09:15-05:00"),
                 ("Lake Mary police investigate overnight shooting", "2026-12-01T08:40-05:00")]
        older = [("Longwood police investigate a late-night shooting at an apartment complex", "2026-11-30T23:40-05:00")]   # 19 h old: outside the 12 h window
        _src(N.P["src"], [])
        with mock.patch("crime.brief_for", return_value=_brief(STALE + older + fresh)):
            cr = N._subscriber_crime(SUB, at=AT, c=N.cfg())
        self.assertEqual([x["title"] for x in cr["items"]], [fresh[0][0], fresh[1][0]])
        self.assertEqual(cr["fresh_hours"], 12)   # Dec 5 2026: new crime only, dated by the source inside the brief's 12 h window

    def test_live_wire_crime_near_the_reader_is_used(self):
        N = self.N
        row = ("cccccccccccccc01", "Sanford police: man shot during an armed robbery near downtown Sanford", "crime", "Sanford, FL", 4, 3, (28.80, -81.27))
        far = ("cccccccccccccc02", "Shooting in downtown Miami leaves two wounded", "crime", "Miami, FL", 4, 3, (25.77, -80.19))
        _src(N.P["src"], [row, far])
        with mock.patch("crime.brief_for", return_value=_brief(STALE)):
            cr = N._subscriber_crime(SUB, at=AT, c=N.cfg())
        self.assertEqual(cr["items"][0].get("cluster_id"), row[0])                      # the reader's own area first
        self.assertEqual(cr["items"][0].get("tier"), "local")
        self.assertEqual([x.get("tier") for x in cr["items"][1:]], ["region"])          # Dec 5 2026: the floor tops up from the region, labelled

    def test_v4_rows_drop_anything_older_than_the_window(self):
        import newsletter as N, newsletter_v4 as V4
        cr = _brief(STALE + [("Deputies arrest Sanford man after armed robbery", "2026-12-01T09:15-05:00")]); cr["fresh_hours"] = 72
        rows = V4._crime_items(cr, {"base_url": "https://blackout.network"}, N, at=AT)
        self.assertEqual([r["title"] for r in rows], ["Deputies arrest Sanford man after armed robbery"])
        html = "".join(V4._crime({"end": AT, "slot": "evening", "crime": cr, "loc_label": "Sanford, FL 32771"}, {"base_url": "https://blackout.network"}, N))
        for t, _ in STALE: self.assertNotIn(t.split(",")[0][:30], html)


if __name__ == "__main__":
    unittest.main()
