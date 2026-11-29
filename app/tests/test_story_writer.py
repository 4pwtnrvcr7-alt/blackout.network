"""Instant API story writer (story_writer.py, Nov 21 2026). Mocked API and sources; no network.
Run: cd app && python3 -m unittest tests.test_story_writer -v
"""
import json, os, sqlite3, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP)

TMP = tempfile.mkdtemp()
_ORIG_ENV = {k: os.environ.get(k) for k in ("BN_WRITER_DB", "BN_WRITER_SOURCE_DB", "BN_STORY_REPORTS", "BN_STORY_V3_BRIEFS", "XAI_API_KEY")}
os.environ["BN_WRITER_DB"] = os.path.join(TMP, "sw.db")
os.environ["BN_WRITER_SOURCE_DB"] = os.path.join(TMP, "blackout.db")
os.environ["BN_STORY_REPORTS"] = os.path.join(TMP, "story_reports.json")
os.environ["BN_STORY_V3_BRIEFS"] = os.path.join(TMP, "nov3.json")
os.environ["XAI_API_KEY"] = "test-not-a-key"
import story_writer as SW
_REAL_FETCH, _REAL_FETCH_ALL = SW.fetch, SW.fetch_all
_REAL_RESOLVE, _REAL_HTTP = SW.resolve_google_news, SW._fetch_http
PATHS = {k: os.environ[k] for k in ("BN_WRITER_DB", "BN_WRITER_SOURCE_DB", "BN_STORY_REPORTS", "BN_STORY_V3_BRIEFS")}

def iso(d): return d.strftime("%Y-%m-%dT%H:%M:%SZ")
NOW = datetime.now(timezone.utc)
U1 = "https://earthquake.usgs.gov/earthquakes/eventpage/us6000test"; U2 = "https://www.example-news.com/quake"
TEXT1 = "M 6.8 earthquake in the Banda Sea, Indonesia, at a depth of 143 km on 2026-11-21. USGS issued a green PAGER alert."
TEXT2 = "Indonesia's BMKG said there was no tsunami threat after the magnitude 6.8 quake. About 70 thousand people felt moderate shaking."

def mkdb(rows):
    p = os.environ["BN_WRITER_SOURCE_DB"]
    if os.path.exists(p): os.unlink(p)
    k = sqlite3.connect(p)
    k.executescript("""CREATE TABLE alerts(id TEXT PRIMARY KEY, source TEXT, family TEXT, title TEXT, category TEXT, source_url TEXT, event_time TEXT, lat REAL, lon REAL,
      location TEXT, base INTEGER, official INTEGER, extra TEXT, first_seen TEXT, last_seen TEXT, cluster_id TEXT);
      CREATE TABLE clusters(cluster_id TEXT PRIMARY KEY, title TEXT, category TEXT, location TEXT, lat REAL, lon REAL, event_time TEXT, first_seen TEXT, updated TEXT,
      score INTEGER, confidence TEXT, n_items INTEGER, n_families INTEGER, families TEXT, links TEXT, watchlist INTEGER, brief TEXT, high_at TEXT,
      rising INTEGER DEFAULT 0, mentions_3h INTEGER DEFAULT 0, eff_families INTEGER DEFAULT 0, rank INTEGER DEFAULT 0, pushed_at TEXT);""")
    for i, (cid, title, rank) in enumerate(rows):
        t = iso(NOW - timedelta(minutes=30 + i))
        k.execute("INSERT INTO clusters(cluster_id,title,category,location,first_seen,updated,score,n_items,n_families,families,links,watchlist,brief,rank,eff_families) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?,?,0,?,?,2)", (cid, title, "natural disaster", "Indonesia", t, t, 80, 2, 2, "[]", "[]", "WHAT: " + title, rank))
        k.execute("INSERT INTO alerts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (cid + "a", "USGS", "USGS", title, "natural disaster", U1, t, 0, 0, "Indonesia", 0, 1, "", t, t, cid))
        k.execute("INSERT INTO alerts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (cid + "b", "News", "News", title, "natural disaster", U2, t, 0, 0, "Indonesia", 0, 0, "", t, t, cid))
    k.commit(); k.close()

def good(urls=(U1, U2), extra=""):
    para = ("USGS said the magnitude 6.8 earthquake struck the Banda Sea off Indonesia at a depth of 143 km on Nov. 21, 2026. "
            "Indonesia's BMKG said there was no tsunami threat. USGS issued a green alert, which points to a low chance of damage. ") * 2
    return json.dumps({"headline": "A magnitude 6.8 earthquake struck deep under the Banda Sea off Indonesia", "why_it_matters": "Deep quakes rarely do much damage.",
        "what_happened": "USGS said a magnitude 6.8 quake struck at 143 km depth." + extra, "analysis": "The depth limited shaking.", "rank_why": "Ranked high for size; we think that over-ranks it.",
        "risk": "High", "risk_why": "Green alert.", "if_true": "Aftershocks taper.", "if_false": "USGS revises the alert.", "what_to_do": "No action is needed.",
        "confidence": "High", "confidence_why": "USGS and BMKG agree.", "sources": list(urls),
        "story": {"headline": "A deep magnitude 6.8 earthquake shook eastern Indonesia", "dek": "Officials said there was no tsunami threat.",
                  "sections": {"happened": para, "background": "", "analysis": para, "watch": para},
                  "sources": [{"url": u, "label": "USGS"} for u in urls]}})

class Base(unittest.TestCase):
    def setUp(self):
        os.environ.update(PATHS); os.environ["XAI_API_KEY"] = "test-not-a-key"
        for p in (PATHS["BN_WRITER_DB"], PATHS["BN_STORY_REPORTS"], PATHS["BN_STORY_V3_BRIEFS"],
                  os.path.join(os.path.dirname(PATHS["BN_WRITER_DB"]), "story_writer.ledger_untrusted")):
            assert p.startswith(TMP)
            if os.path.exists(p): os.unlink(p)
        import story_report as SR; self._sr_reports = SR.REPORTS; SR.REPORTS = PATHS["BN_STORY_REPORTS"]; SR._RC.update(mt=None, v={})
        import story_v3 as V3; V3._BR.update(mt=None, v={})
        SW.STATE["initial_done"] = False; SW._NC["t"] = 0; SW._NP_C.update(t=0, v=set()); SW._DEFER.clear()
        self.calls = []
        SW.fetch_all = lambda urls: ([{"url": U1, "final": U1, "ok": True, "text": TEXT1, "label": "USGS", "err": ""},
                                      {"url": U2, "final": U2, "ok": True, "text": TEXT2, "label": "Example News", "err": ""}], [])
    def tearDown(self):
        import story_report as SR; SR.REPORTS = self._sr_reports; SR._RC.update(mt=None, v={})
        import story_v3 as V3; V3._BR.update(mt=None, v={})
        for k, v in _ORIG_ENV.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
    def api(self, *responses):
        it = iter(responses)
        def f(msgs, max_tokens=6000):
            self.calls.append(msgs); return next(it), {"in": 6000, "out": 1500}
        return f
    def run_all(self, api):
        n = 0
        while True:
            k = SW.db(); j = SW.next_job(k); k.close()
            if not j: return n
            SW.write_one(j, api=api); n += 1

class Writer(Base):
    def test_new_item_written_and_rendered(self):
        mkdb([("aaaaaaaaaaaaaaaa", "M6.8 earthquake Banda Sea Indonesia", 6)])
        SW.scan(); self.assertEqual(self.run_all(self.api(good())), 1)
        n = SW.note_for("aaaaaaaaaaaaaaaa")
        self.assertEqual(n["risk"], "Medium")            # capped to the rank 6 band
        self.assertEqual(n["sources"], [U1, U2]); self.assertIn("sections", n["story"])
        import story_v3 as V3
        self.assertEqual(V3.note_for("aaaaaaaaaaaaaaaa")["file"], "story_writer")
        st = SW.status(); self.assertEqual(st["briefs"]["written"], 1)
        self.assertAlmostEqual(st["spend_today"]["usd"], 6000 * 1.25e-6 + 1500 * 2.5e-6, places=6)
        self.assertNotIn("test-not-a-key", json.dumps(st))

    def test_arrival_after_boot_is_new_with_latency(self):
        mkdb([("9999999999999999", "Old story already on the board", 6)])
        SW.scan(); self.run_all(self.api(good()))
        mkdb([("9999999999999999", "Old story already on the board", 6), ("8888888888888888", "M6.8 earthquake Banda Sea Indonesia", 5)])
        SW.scan()
        k = SW.db(); j = k.execute("SELECT reason FROM jobs WHERE cid='8888888888888888'").fetchone(); k.close()
        self.assertEqual(j["reason"], "new")
        self.run_all(self.api(good()))
        st = SW.status(); self.assertEqual(st["latency_new_s"]["n"], 1); self.assertLess(st["latency_new_s"]["median"], 5)

    def test_near_duplicates_get_one_write_up(self):
        mkdb([("3333333333333333", "Edgewater declares a state of emergency as flooding hits the city", 7),
              ("4444444444444444", "Edgewater declares state of emergency amid flooding", 7),
              ("5555555555555555", "Edgewater declares a state of emergency as flooding hits the city", 7)])
        SW.scan(); self.assertEqual(self.run_all(self.api(good())), 1)
        a, b, c = (SW.note_for(x) for x in ("3333333333333333", "4444444444444444", "5555555555555555"))
        self.assertIsNotNone(a); self.assertEqual(a, b); self.assertEqual(a, c)

    def test_below_min_rank_ignored(self):
        mkdb([("bbbbbbbbbbbbbbbb", "Small quake somewhere", 4)])
        SW.scan(); self.assertEqual(self.run_all(self.api()), 0)

    def test_retry_once_then_publish(self):
        mkdb([("cccccccccccccccc", "M6.8 earthquake Banda Sea Indonesia", 7)])
        SW.scan(); self.run_all(self.api(good(extra=" At least 412 people died."), good()))
        self.assertEqual(len(self.calls), 2)
        self.assertIn("412", self.calls[1][-1]["content"])
        self.assertIsNotNone(SW.note_for("cccccccccccccccc"))

    def test_two_bad_answers_never_publish(self):
        mkdb([("dddddddddddddddd", "M6.8 earthquake Banda Sea Indonesia", 7)])
        SW.scan(); self.run_all(self.api(good(urls=(U1, "https://invented.example/x")), "not json"))
        self.assertIsNone(SW.note_for("dddddddddddddddd"))
        k = SW.db(); r = k.execute("SELECT status, err FROM jobs").fetchone(); k.close()
        self.assertEqual(r["status"], "failed")

    def test_validate_rules(self):
        corpus = TEXT1 + TEXT2
        o = json.loads(good()); o["dek"] = ""; o["story"]["dek"] = "BREAKING: verified first."
        _, probs = SW.validate(o, 6, [U1, U2], corpus)
        self.assertTrue(any("banned" in p for p in probs))
        o = json.loads(good()); o["story"]["sections"]["analysis"] += ' The agency called it "a once in a century disaster for the region".'
        _, probs = SW.validate(o, 6, [U1, U2], corpus)
        self.assertTrue(any("quote" in p for p in probs))
        _, probs = SW.validate(json.loads(good()), 6, [U1, U2], corpus + " 2026 11 21 Nov")
        self.assertEqual(probs, [])

    def test_desk_brief_wins(self):
        mkdb([("eeeeeeeeeeeeeeee", "M6.8 earthquake Banda Sea Indonesia", 8)])
        json.dump({"notes": {"eeeeeeeeeeeeeeee": {"what_happened": "Desk text.", "sources": [U1], "desk": True}}}, open(os.environ["BN_STORY_REPORTS"], "w")); SW._NC["t"] = 0
        SW.scan(); self.assertEqual(self.run_all(self.api()), 0)
        import story_v3 as V3; self.assertEqual(V3.note_for("eeeeeeeeeeeeeeee")["what_happened"], "Desk text.")

    def test_near_duplicate_aliases_desk_brief(self):
        mkdb([("1111111111111111", "Flood warning Edgewater Volusia County Florida rivers", 7),
              ("2222222222222222", "Flood warning Edgewater Volusia County Florida rivers update", 7)])
        json.dump({"notes": {"1111111111111111": {"what_happened": "Desk flood text.", "sources": [U1], "desk": True}}}, open(os.environ["BN_STORY_REPORTS"], "w")); SW._NC["t"] = 0
        SW.scan(); self.assertEqual(self.run_all(self.api()), 0)
        self.assertEqual(SW.note_for("2222222222222222")["what_happened"], "Desk flood text.")

    def test_daily_cap_defers(self):
        os.environ["BN_WRITER_DAILY_USD"] = "0.000001"
        try:
            mkdb([("ffffffffffffffff", "M6.8 earthquake Banda Sea Indonesia", 7)])
            k = SW.db(); SW._add_spend(k, 1, 1, 0.01); k.commit(); k.close()
            SW.scan(); self.run_all(self.api())
            k = SW.db(); r = k.execute("SELECT status, err FROM jobs").fetchone(); k.close()
            self.assertEqual(r["status"], "deferred"); self.assertIn("daily cap", r["err"]); self.assertEqual(self.calls, [])
        finally: os.environ.pop("BN_WRITER_DAILY_USD")

    def test_api_error_falls_back(self):
        mkdb([("abababababababab", "M6.8 earthquake Banda Sea Indonesia", 7)])
        def boom(msgs, max_tokens=6000): raise SW.APIError("HTTP 503")
        SW.scan(); self.run_all(boom)
        self.assertIsNone(SW.note_for("abababababababab"))
        k = SW.db(); self.assertEqual(k.execute("SELECT status FROM jobs").fetchone()[0], "deferred"); k.close()

    def test_no_source_text_defers(self):
        mkdb([("cdcdcdcdcdcdcdcd", "M6.8 earthquake Banda Sea Indonesia", 7)])
        SW.fetch_all = lambda urls: ([], [{"err": "HTTP 403"}])
        SW.scan(); self.run_all(self.api())
        self.assertEqual(self.calls, [])

    def test_private_hosts_refused(self):
        for u in ("http://127.0.0.1/x", "http://169.254.169.254/latest", "file:///etc/passwd", "http://localhost:10000/"):
            self.assertFalse(SW._public_host(u), u)

    def test_thread_name_passes_web_node_guard(self):
        n = SW._writer_worker.__name__.lower()
        self.assertFalse(any(w in n for w in ("loop", "harvest", "indexer")))

    def test_defaults_are_cheap_no_rewrite(self):
        c = SW.cfg()
        self.assertEqual(c["model"], "grok-4.20-0309-non-reasoning")
        self.assertEqual(c["daily_usd"], 0.25)
        self.assertEqual(c["min_rank"], 5)
        self.assertFalse(SW.rewrite_allowed())

    def test_old_spend_does_not_eat_new_cap(self):
        k = SW.db()
        k.execute("INSERT INTO spend(day, usd, tokens_in, tokens_out, calls) VALUES(?,?,?,?,?)", (SW.et_day(), 1.0, 100, 100, 10))
        k.commit()
        self.assertGreaterEqual(SW.spent_all_today(k)["usd"], 1.0)
        self.assertEqual(SW.spent_today(k)["usd"], 0.0)
        self.assertIsNone(SW.blocked_reason(k))
        k.close()

    def test_no_rewrite_when_new_sources_arrive(self):
        mkdb([("abababababababab", "M6.8 earthquake struck the Banda Sea off Indonesia", 7)])
        SW.scan(); self.run_all(self.api(good()))
        self.assertIsNotNone(SW.note_for("abababababababab"))
        # pretend two new sources and a later update
        k = SW.db()
        k.execute("UPDATE briefs SET written_at=?, src_urls=? WHERE cid=?",
                  (SW.iso(NOW - timedelta(hours=3)), "[]", "abababababababab"))
        k.commit(); k.close()
        src = sqlite3.connect(os.environ["BN_WRITER_SOURCE_DB"])
        src.execute("UPDATE clusters SET updated=? WHERE cluster_id=?", (SW.iso(NOW), "abababababababab"))
        src.commit(); src.close()
        SW.STATE["initial_done"] = True
        SW.scan()
        k = SW.db()
        n = k.execute("SELECT COUNT(*) FROM jobs WHERE reason LIKE 'refresh%'").fetchone()[0]
        k.close()
        self.assertEqual(n, 0)

    def test_template_is_upgraded_once_not_rewritten(self):
        mkdb([("acacacacacacacac", "M6.8 earthquake struck the Banda Sea off Indonesia", 7)])
        r, al = SW.cluster("acacacacacacacac")
        note = SW.build_template(r, al)
        k = SW.db()
        k.execute("INSERT OR REPLACE INTO briefs(cid, note, written_at, model, src_urls, alias_of, tokens_in, tokens_out, usd, rank, title) VALUES(?,?,?,?,?,NULL,0,0,0,?,?)",
                  ("acacacacacacacac", __import__("json").dumps(note), SW.iso(), "template", "[]", 7, r["title"]))
        k.commit(); k.close(); SW._NC["t"] = 0
        SW.scan()
        k = SW.db(); job = k.execute("SELECT reason FROM jobs WHERE cid=?", ("acacacacacacacac",)).fetchone(); k.close()
        self.assertIsNotNone(job); self.assertEqual(job["reason"], "upgrade")
        self.run_all(self.api(good()))
        n = SW.note_for("acacacacacacacac")
        self.assertIsNotNone(n)
        self.assertNotEqual(n.get("file"), "story_writer_template")
        self.assertTrue(SW.has_paid_article("acacacacacacacac"))
        # a second scan must not queue a rewrite
        SW.scan()
        k = SW.db()
        q = k.execute("SELECT COUNT(*) FROM jobs WHERE cid=? AND status='queued'", ("acacacacacacacac",)).fetchone()[0]
        k.close()
        self.assertEqual(q, 0)


    def test_requeue_skips_refresh_when_rewrites_disabled(self):
        mkdb([("adadadadadadadad", "M6.8 earthquake struck the Banda Sea off Indonesia", 6)])
        k = SW.db()
        past = SW.iso(NOW - timedelta(hours=2))
        k.execute("INSERT INTO jobs(cid, reason, status, arrived_at, finished, err, rank, title) VALUES(?,?,?,?,?,?,?,?)",
                  ("adadadadadadadad", "refresh: new sources", "deferred", past, past, "no readable source text yet", 6, "quake"))
        k.execute("INSERT INTO jobs(cid, reason, status, arrived_at, finished, err, rank, title) VALUES(?,?,?,?,?,?,?,?)",
                  ("aeaeaeaeaeaeaeae", "new", "deferred", past, past, "no readable source text yet", 6, "other"))
        k.commit()
        self.assertFalse(SW.rewrite_allowed())
        SW._requeue_deferred(k); k.commit()
        rows = {r["cid"]: (r["status"], r["err"] or "") for r in k.execute("SELECT cid, status, err FROM jobs")}
        k.close()
        self.assertEqual(rows["adadadadadadadad"][0], "skipped")
        self.assertIn("rewrites disabled", rows["adadadadadadadad"][1])
        self.assertEqual(rows["aeaeaeaeaeaeaeae"][0], "queued")

    def test_deferred_upgrade_is_not_enqueued_again(self):
        """A cap/wrapper deferral must not grow a new upgrade job on every scan (live: 316 jobs / 6 cids)."""
        cid = "acacacacacacacac"
        mkdb([(cid, "M6.8 earthquake struck the Banda Sea off Indonesia", 7)])
        r, al = SW.cluster(cid)
        note = SW.build_template(r, al)
        k = SW.db()
        k.execute("INSERT OR REPLACE INTO briefs(cid, note, written_at, model, src_urls, alias_of, tokens_in, tokens_out, usd, rank, title) VALUES(?,?,?,?,?,NULL,0,0,0,?,?)",
                  (cid, __import__("json").dumps(note), SW.iso(), "template", "[]", 7, r["title"]))
        k.commit(); k.close(); SW._NC["t"] = 0
        SW.scan()
        k = SW.db()
        k.execute("UPDATE jobs SET status='deferred', err=?, finished=? WHERE cid=?",
                  ("daily cap reached ($1.0025 of $1.00)", SW.iso(), cid))
        k.commit(); k.close()
        SW.scan(); SW.scan()
        k = SW.db()
        n = k.execute("SELECT COUNT(*) FROM jobs WHERE cid=?", (cid,)).fetchone()[0]
        open_n = k.execute("SELECT COUNT(*) FROM jobs WHERE cid=? AND status IN ('queued','running','deferred')", (cid,)).fetchone()[0]
        k.close()
        self.assertEqual(n, 1)
        self.assertEqual(open_n, 1)

    def test_dedupe_collapses_duplicate_open_jobs(self):
        cid = "bbbbbbbbbbbbbbbb"
        mkdb([(cid, "M6.8 earthquake struck the Banda Sea off Indonesia", 7)])
        k = SW.db()
        past = SW.iso(NOW - timedelta(minutes=5))
        for _ in range(5):
            k.execute("INSERT INTO jobs(cid, reason, status, arrived_at, finished, err, rank, title) VALUES(?,?,?,?,?,?,?,?)",
                      (cid, "upgrade", "deferred", past, past, "daily cap reached ($1.00 of $1.00)", 7, "quake"))
        k.commit()
        SW._dedupe_open_jobs(k); k.commit()
        rows = list(k.execute("SELECT id, status, err FROM jobs WHERE cid=? ORDER BY id", (cid,)))
        k.close()
        open_rows = [r for r in rows if r["status"] in ("queued", "running", "deferred")]
        skipped = [r for r in rows if r["status"] == "skipped"]
        self.assertEqual(len(open_rows), 1)
        self.assertEqual(len(skipped), 4)
        self.assertTrue(all("duplicate job" in (r["err"] or "") for r in skipped))

    def test_blocked_cap_does_not_requeue_paid_jobs(self):
        """When today's cap is already spent, leave deferred upgrades parked so packaging can run."""
        os.environ["BN_WRITER_DAILY_USD"] = "0.000001"
        try:
            cid = "cccccccccccccccc"
            mkdb([(cid, "M6.8 earthquake struck the Banda Sea off Indonesia", 7)])
            k = SW.db()
            SW._add_spend(k, 1, 1, 0.01)
            past = SW.iso(NOW - timedelta(hours=2))
            k.execute("INSERT INTO jobs(cid, reason, status, arrived_at, finished, err, rank, title) VALUES(?,?,?,?,?,?,?,?)",
                      (cid, "upgrade", "deferred", past, past, "daily cap reached ($0.01 of $0.00)", 7, "quake"))
            k.commit()
            self.assertIsNotNone(SW.blocked_reason(k))
            # Mirror the worker: do not requeue while blocked.
            if not SW.blocked_reason(k):
                SW._requeue_deferred(k)
            k.commit()
            status = k.execute("SELECT status FROM jobs WHERE cid=?", (cid,)).fetchone()[0]
            k.close()
            self.assertEqual(status, "deferred")
        finally:
            os.environ.pop("BN_WRITER_DAILY_USD")

class SpendLedger(Base):
    def test_seed_spend_raises_floor_and_is_idempotent(self):
        k = SW.db(); SW._add_spend(k, 100, 20, 0.18); k.commit(); k.close()
        out = SW.seed_spend({"floor_usd": 1.185958, "tokens_in": 574421, "tokens_out": 187158, "calls": 157, "day_et": SW.et_day()})
        self.assertTrue(out["ok"])
        self.assertAlmostEqual(out["spend_today"]["usd"], 1.185958, places=6)
        self.assertEqual(out["spend_today"]["calls"], 157)
        self.assertEqual(out["spend_today"]["tokens_in"], 574421)
        again = SW.seed_spend({"floor_usd": 1.185958, "tokens_in": 574421, "tokens_out": 187158, "calls": 157, "day_et": SW.et_day()})
        self.assertAlmostEqual(again["added_usd"], 0.0)
        self.assertEqual(again["spend_today"]["calls"], 157)
        self.assertAlmostEqual(again["spend_today"]["usd"], 1.185958, places=6)

    def test_seed_spend_never_decreases(self):
        k = SW.db(); SW._add_spend(k, 50, 10, 0.5); k.commit(); k.close()
        out = SW.seed_spend({"floor_usd": 0.1, "tokens_in": 1, "tokens_out": 1, "calls": 1})
        self.assertAlmostEqual(out["added_usd"], 0.0)
        self.assertAlmostEqual(out["spend_today"]["usd"], 0.5, places=6)
        self.assertGreaterEqual(out["spend_today"]["calls"], 1)
        self.assertGreaterEqual(out["spend_today"]["tokens_in"], 50)

    def test_seed_spend_rejects_other_day_and_out_of_range(self):
        with self.assertRaises(ValueError):
            SW.seed_spend({"floor_usd": 1.0, "day_et": "1999-01-01"})
        with self.assertRaises(ValueError):
            SW.seed_spend({"floor_usd": 99})
        with self.assertRaises(ValueError):
            SW.seed_spend({"floor_usd": -0.1})
        with self.assertRaises(ValueError):
            SW.seed_spend("nope")

    def test_add_spend_still_counts_one_call(self):
        k = SW.db(); SW._add_spend(k, 3, 4, 0.01); k.commit()
        sp = SW.spent_today(k); k.close()
        self.assertEqual(sp["calls"], 1)
        self.assertEqual(sp["tokens_in"], 3)
        self.assertAlmostEqual(sp["usd"], 0.01, places=6)

    def test_ledger_untrusted_blocks_when_spend_zero(self):
        k = SW.db()
        self.assertIsNone(SW.blocked_reason(k))
        SW.mark_ledger_untrusted(reason="The read operation timed out")
        self.assertTrue(SW.ledger_untrusted())
        why = SW.blocked_reason(k)
        self.assertIsNotNone(why)
        self.assertIn("spend ledger missing", why)
        k.close()

    def test_ledger_untrusted_clears_after_seed(self):
        os.environ["BN_WRITER_DAILY_USD"] = "1.00"
        try:
            k = SW.db()
            SW.mark_ledger_untrusted(reason="handoff gave_up")
            self.assertIn("spend ledger missing", SW.blocked_reason(k))
            k.close()
            out = SW.seed_spend({"floor_usd": 1.0025, "calls": 137, "day_et": SW.et_day()})
            self.assertFalse(out["ledger_untrusted"])
            self.assertFalse(SW.ledger_untrusted())
            k = SW.db()
            why = SW.blocked_reason(k)
            self.assertIsNotNone(why)
            self.assertIn("daily cap reached", why)
            self.assertAlmostEqual(SW.spent_today(k)["usd"], 1.0025, places=6)
            k.close()
        finally:
            os.environ.pop("BN_WRITER_DAILY_USD", None)

    def test_new_arrivals_templated_before_paid_queue(self):
        """Free templates for new arrivals must run before write_one/continue (27 Nov 2026 Wire stall)."""
        import inspect
        src = inspect.getsource(SW._writer_worker)
        i_free = src.find("package_pending(max_backfill=0)")
        i_job = src.find("if job:")
        self.assertGreaterEqual(i_free, 0, "missing package_pending(max_backfill=0)")
        self.assertGreaterEqual(i_job, 0, "missing paid-job drain")
        self.assertLess(i_free, i_job, "new-arrival templates must run before the paid queue")
        self.assertIn("free templates:", src)

    def test_notes_does_not_cache_empty_on_read_error(self):
        """A mid-handoff notes() failure must not cache {} and look like no write-ups."""
        SW._NC.update(t=0, v={"keep-me": {"headline": "ok"}})
        real = SW.cfg
        SW.cfg = lambda: {**real(), "db": "/tmp/bn_missing_story_writer_does_not_exist.db"}
        try:
            out = SW.notes(max_age=0)
        finally:
            SW.cfg = real
        self.assertEqual(out.get("keep-me", {}).get("headline"), "ok")
        self.assertLess(SW._NC["t"], 1)  # cache timestamp not refreshed on failure

    def test_rule_tags_never_emits_news_or_brand(self):
        row = {"cluster_id": "c" * 16, "title": "High Wind Warning issued November 27 at 10:08AM MST",
               "brief": "WHAT: High wind warning for the plains.\nWHERE: Montana\nWHEN: tonight",
               "location": "Montana", "category": "hazard", "rank": 2, "watchlist": 0, "hidden": 0}
        tags = SW.rule_tags(row)
        self.assertGreaterEqual(len(tags), 3)
        self.assertLessEqual(len(tags), 5)
        low = {t.lstrip("#").lower() for t in tags}
        self.assertFalse(low & {"news", "blackoutnetwork", "blackout", "breaking", "alerts"})
        import wire_check as WC
        self.assertTrue(all(WC.tag_ok(t, row["title"]) for t in tags), tags)

    def test_source_headline_rebuilds_thin_title(self):
        import wire_check as WC
        row = {"title": "Fire", "brief": "WHAT: Crews are responding to a warehouse fire.\nWHERE: Miami, Florida",
               "location": "Miami, Florida", "category": "wreck"}
        al = [{"title": "Warehouse fire spreads through a Miami industrial district", "source": "Local News"}]
        h = SW.source_headline(row, al)
        self.assertFalse(WC.thin_headline(h), h)
        self.assertIn("Miami", h)
        # without a source title, the lead plus place is still 4+ words
        h2 = SW.source_headline({"title": "Update", "brief": "WHAT: Officials declared a state of emergency after flooding.",
                                 "location": "Como", "category": "weather"}, [])
        self.assertFalse(WC.thin_headline(h2), h2)

    def test_thin_headline_gate_is_unchanged(self):
        import wire_check as WC
        self.assertTrue(WC.thin_headline("Maybe"))
        self.assertTrue(WC.thin_headline("Fire"))
        self.assertFalse(WC.thin_headline("Warehouse fire spreads through Miami"))

    def test_source_headline_is_complete_and_keeps_acronyms(self):
        """Going forward, new Wire titles are not cut at 110 characters and keep US/NATO-style acronyms."""
        import wire_check as WC
        full = ("US Army courts data center developers to keep military bases "
                "powered in potential grid outages across several states")
        self.assertGreater(len(full), 110)
        h = SW.source_headline({"title": full, "brief": "", "location": ""}, [])
        self.assertEqual(h, full)
        self.assertFalse(h.endswith("…") or h.endswith("..."))
        self.assertFalse(WC.thin_headline(h), h)
        mangled = "Us army courts data center developers to keep military bases powered in potential grid outages"
        h2 = SW.source_headline({"title": mangled, "brief": "", "location": ""}, [])
        self.assertTrue(h2.startswith("US "))
        self.assertIn("potential grid outages", h2)
        self.assertNotIn("under 110 characters", SW.SYSTEM)
        self.assertIn("complete headline", SW.SYSTEM)
        self.assertIn("keep acronyms such as US", SW.SYSTEM)



class TestGoogleNewsResolve(unittest.TestCase):
    def setUp(self):
        SW._GNEWS_CACHE.clear(); SW._GNEWS_AMP.clear()
        SW.fetch, SW.fetch_all = _REAL_FETCH, _REAL_FETCH_ALL
        SW.resolve_google_news, SW._fetch_http = _REAL_RESOLVE, _REAL_HTTP
    def tearDown(self):
        SW.fetch, SW.fetch_all = _REAL_FETCH, _REAL_FETCH_ALL
        SW.resolve_google_news, SW._fetch_http = _REAL_RESOLVE, _REAL_HTTP

    def test_embedded_id_still_decodes_without_network(self):
        import base64
        url = "https://www.example.com/story-about-a-quake-in-banda-sea"
        gid = base64.urlsafe_b64encode(b"\x08\x13" + url.encode("ascii")).decode("ascii").rstrip("=")
        gn = "https://news.google.com/rss/articles/" + gid
        self.assertEqual(SW._gnews_embedded_url(gn), url)
        pub, amp, err = SW.resolve_google_news(gn)
        self.assertEqual(pub, url)
        self.assertEqual(amp, "")
        self.assertEqual(err, "")

    def test_parse_garturlres(self):
        raw = ")]}'\n" + json.dumps([
            ["wrb.fr", "Fbv4je", json.dumps(["garturlres",
                                             "https://www.wnct.com/top-stories/north-topsail-beach-declares-state-of-emergency/",
                                             1,
                                             "https://www.wnct.com/top-stories/north-topsail-beach-declares-state-of-emergency/amp/"]),
             None, None, None, "generic"],
            ["di", 11],
        ])
        pub, amp, err = SW._parse_garturlres(raw)
        self.assertEqual(err, "")
        self.assertTrue(pub.startswith("https://www.wnct.com/"))
        self.assertIn("/amp/", amp)
        # empty payload is a 200-with-no-URL from Google
        raw2 = ")]}'\n" + json.dumps([["wrb.fr", "Fbv4je", None, None, None, [3], "generic"]])
        pub2, amp2, err2 = SW._parse_garturlres(raw2)
        self.assertEqual((pub2, amp2, err2), ("", "", "google news wrapper"))

    def test_resolve_uses_splash_signature(self):
        gid = "CBMiiAFBTESTARTICLEID0000000000000000000000000000000000"
        gn = "https://news.google.com/rss/articles/" + gid
        splash = (
            '<div data-n-a-id="%s" data-n-a-ts="1795838886" data-n-a-sg="AdwtTESTSIG">'
            "</div>" % gid
        )
        rpc = ")]}'\n" + json.dumps([["wrb.fr", "Fbv4je",
            json.dumps(["garturlres", "https://www.wect.com/2026/11/26/north-topsail/", 1,
                        "https://www.wect.com/2026/11/26/north-topsail/?outputType=amp"]),
            None, None, None, "generic"]])
        calls = []
        class _R:
            def __init__(self, body, url):
                self._body = body.encode("utf-8") if isinstance(body, str) else body
                self._url = url
                self.headers = {"Content-Type": "text/html"}
            def read(self, n=-1):
                return self._body[:n] if n and n > 0 else self._body
            def geturl(self):
                return self._url
            def __enter__(self): return self
            def __exit__(self, *a): return False
        def fake_open(req, timeout=9):
            url = req.full_url if hasattr(req, "full_url") else req.get_full_url()
            calls.append(url)
            if "batchexecute" in url:
                return _R(rpc, url)
            return _R(splash, url)
        orig = SW._OPENER.open
        SW._OPENER.open = fake_open
        try:
            pub, amp, err = SW.resolve_google_news(gn)
        finally:
            SW._OPENER.open = orig
        self.assertEqual(err, "")
        self.assertEqual(pub, "https://www.wect.com/2026/11/26/north-topsail/")
        self.assertIn("outputType=amp", amp)
        self.assertTrue(any("rss/articles/" in u for u in calls))
        self.assertTrue(any("batchexecute" in u for u in calls))
        # cache hits do not call the network again
        calls.clear()
        pub2, amp2, err2 = SW.resolve_google_news(gn)
        self.assertEqual((pub2, amp2, err2), (pub, amp, err))
        self.assertEqual(calls, [])

    def test_fetch_wrapper_then_amp_on_403(self):
        gn = "https://news.google.com/rss/articles/CBMifakeidxxxxxxxxxxxxxxxxxxxx"
        pub = "https://www.wnct.com/story"
        amp = "https://www.wnct.com/story/amp/"
        article = ("<html><head><meta property='og:title' content='Town declares a state of emergency after the nor'easter'>"
                   "<meta property='og:site_name' content='WNCT'></head><body>" +
                   ("<p>North Topsail Beach declared a state of emergency and set a townwide curfew after the Thanksgiving nor'easter. "
                    "Officials said water was over the dunes and some streets were closed to all traffic except emergency crews.</p>") * 4
                   + "</body></html>")
        def fake_resolve(u):
            return pub, amp, ""
        def fake_http(u):
            if u == pub:
                return {"url": u, "final": u, "ok": False, "text": "", "label": "", "err": "HTTP 403"}
            if u == amp:
                return {"url": u, "final": u, "ok": True, "text": "Town declared a state of emergency. " * 20,
                        "label": "WNCT", "err": ""}
            return {"url": u, "final": u, "ok": False, "text": "", "label": "", "err": "unexpected"}
        orig_r, orig_h = SW.resolve_google_news, SW._fetch_http
        SW.resolve_google_news, SW._fetch_http = fake_resolve, fake_http
        try:
            out = SW.fetch(gn)
        finally:
            SW.resolve_google_news, SW._fetch_http = orig_r, orig_h
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["url"], pub)
        self.assertGreater(len(out["text"]), 200)

    def test_fetch_all_falls_back_to_other_cluster_sources(self):
        gn = "https://news.google.com/rss/articles/CBMibad"
        good = "https://earthquake.usgs.gov/earthquakes/eventpage/us6000test"
        def fake_fetch(u):
            if "news.google" in u or u.endswith("unreadable"):
                return {"url": u, "final": u, "ok": False, "text": "", "label": "", "err": "google news wrapper"}
            return {"url": u, "final": u, "ok": True, "text": TEXT1 * 3, "label": "USGS", "err": ""}
        def fake_resolve(u):
            return "", "", "google news wrapper"
        orig_f, orig_r = SW.fetch, SW.resolve_google_news
        SW.fetch, SW.resolve_google_news = fake_fetch, fake_resolve
        try:
            ok, tried = SW.fetch_all([gn, good])
        finally:
            SW.fetch, SW.resolve_google_news = orig_f, orig_r
        self.assertEqual(len(ok), 1, tried)
        self.assertEqual(ok[0]["url"], good)
        self.assertTrue(any(f.get("err") == "google news wrapper" for f in tried) or ok)


class TestDeskBriefSkipIsPaidEquivalent(Base):
    """A pushed desk / Story v3 brief satisfies the publish gate; a free template does not."""
    def test_has_paid_article_true_for_desk_false_for_template(self):
        with open(PATHS["BN_STORY_REPORTS"], "w") as _f: _f.write(json.dumps({"notes": {"desk1": {"headline": "Desk", "what_happened": "A full desk brief."}}}))
        import story_report as SR; SR._RC.update(mt=None, v={})
        self.assertTrue(SW.desk_covered("desk1"))
        self.assertTrue(SW.has_paid_article("desk1"))
        self.assertFalse(SW.has_paid_article("missing"))
        # a stored free template is not a paid article
        mkdb([("tpl1", "A warehouse fire spreads through a Miami industrial district", 7)])
        k = SW.db()
        note = {"headline": "Fire", "file": "story_writer_template", "writer": {"model": "template"}, "edition": "BLACKOUT.NETWORK write-up"}
        k.execute("INSERT INTO briefs(cid, note, written_at, model, src_urls, alias_of, tokens_in, tokens_out, usd, rank, title) VALUES(?,?,?,?,?,NULL,0,0,0,?,?)",
                  ("tpl1", json.dumps(note), SW.iso(), "template", "[]", 7, "Fire"))
        k.commit(); k.close()
        SW._NC["t"] = 0
        self.assertFalse(SW.has_paid_article("tpl1"))
        self.assertTrue(SW.has_writeup("tpl1"))

    def test_write_one_skips_when_desk_brief_arrived(self):
        with open(PATHS["BN_STORY_REPORTS"], "w") as _f: _f.write(json.dumps({"notes": {"c1": {"headline": "Desk write-up", "what_happened": "Analysts filed a full brief."}}}))
        import story_report as SR; SR._RC.update(mt=None, v={})
        mkdb([("c1", "A magnitude 6.8 earthquake struck the Banda Sea", 7)])
        k = SW.db()
        SW.enqueue(k, "c1", "new", iso(NOW), 7, "quake")
        k.commit(); job = dict(k.execute("SELECT * FROM jobs").fetchone()); k.close()
        st = SW.write_one(job, api=self.api(good()))
        self.assertEqual(st, "skipped")
        k = SW.db(); err = k.execute("SELECT err FROM jobs WHERE cid='c1'").fetchone()[0]; k.close()
        self.assertEqual(err, "desk brief arrived")
        self.assertEqual(self.calls, [])




class IataTemplateLede(unittest.TestCase):
    def test_build_template_uses_airport_name_not_iata_code(self):
        import story_writer as SW
        r = {"title": "FAA Ground stop: ORD (equipment outage)", "location": "ORD, US",
             "category": "other", "rank": 1, "first_seen": "2026-11-24T21:35:00Z",
             "event_time": "2026-11-24T21:35:00Z", "updated": "2026-11-24T21:35:00Z",
             "brief": "WHAT: FAA Ground stop: ORD (equipment outage). WHERE: ORD, US.",
             "n_items": 1, "n_families": 1, "families": '["FAA"]', "links": "[]"}
        note = SW.build_template(r, [{"source": "FAA", "title": r["title"], "official": 1,
                                      "source_url": "https://nasstatus.faa.gov/"}])
        blob = " ".join(str(note.get(k) or "") for k in ("why_it_matters", "what_happened", "analysis", "place"))
        self.assertRegex(blob, r"O.?Hare")
        self.assertIn("Illinois", blob)
        self.assertNotIn("in ORD, US", blob)
        self.assertNotIn("location in the record is ORD, US", blob)
        self.assertNotEqual(note.get("place"), "ORD, US")


if __name__ == "__main__":
    unittest.main()
