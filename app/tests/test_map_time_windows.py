"""/map time filter (Matt t446u): 24h, 7d and 30d answer with their own slice of the stored history. Run: cd app && python3 -m unittest tests.test_map_time_windows -v"""
import os, re, sys, time, unittest
from unittest import mock
from datetime import datetime, timezone, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import heat3, signal_map

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IX = {c: i for i, c in enumerate(heat3.COLS)}
def iso(days=0, hours=0):
    # evaluated at call time (a full-suite run can be minutes after import); every fixture age sits 30 minutes off a window edge
    return (datetime.now(timezone.utc) - timedelta(days=days, hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")

def mk(i, age_h, rank=5, s="summary"):
    t = iso(hours=age_h)
    return [i, 40.0 + (hash(i) % 10) / 10, -74.0, rank, "crime", "na", t, "Headline " + i, "New York, NY, USA", "Src", "https://e.x/" + i, "city", t, s]

def wire_item(i, age_h, loc="Phoenix, AZ, USA", rank=5):
    t = iso(hours=age_h)
    return {"id": i, "t": t, "h": "Fire in Phoenix " + i, "s": "", "k": "crime", "g": "na", "r": rank, "loc": loc, "src": ["X"], "l": [{"s": "X", "u": "https://e.x/a"}],
            "fs": t, "lat": 33.45, "lon": -112.07}

def reset_hx(rows=None, ok=True, building=False):
    with heat3._HX_LK:
        heat3._HX.update(rows=rows or [], t=time.time(), ver=heat3._HX["ver"] + 1, ok=ok, building=building, err=None, oldest="", newest="")
    heat3._WC.clear()

class WindowRows(unittest.TestCase):
    def setUp(self):
        # the map's own feed: only the last ~30 h (the scanner and wire_fill never reach further back)
        self.base = [mk("n%d" % i, 0.5 + i) for i in range(20)] + [mk("d%d" % i, 26.5 + i) for i in range(5)]
        # the stored Wire history: one story every 6 h for 40 days
        self.hist = [mk("h%d" % i, 6 * i + 3.5) for i in range(160)]
        reset_hx(self.hist)

    def ids(self, win):
        rows, info = heat3.window_rows(self.base, heat3.COLS, win)
        return rows, info

    def test_24h_includes_history_inside_the_day(self):
        rows, info = self.ids("24h")
        ts = [r[IX["t"]] for r in rows]
        self.assertTrue(all(t >= iso(hours=24) for t in ts))
        self.assertGreater(len(rows), 20)            # Dec 4: 24h also merges stored history inside the last day
        self.assertTrue(info["history"] and info["history"]["ready"])
        self.assertFalse(any(t < iso(hours=24) for t in ts))

    def test_7d_adds_history_and_respects_the_boundary(self):
        rows, _ = self.ids("7d")
        ts = [r[IX["t"]] for r in rows]
        self.assertGreater(len(rows), len(self.ids("24h")[0]))
        self.assertTrue(all(t >= iso(days=7) for t in ts))
        self.assertTrue(any(t < iso(days=3) for t in ts))                       # reaches back several days
        self.assertFalse(any(t < iso(days=7) for t in ts))
        self.assertEqual(len(rows), len({r[0] for r in rows}))                  # deduplicated

    def test_30d_is_deeper_than_7d_and_24h(self):
        n24, n7, n30 = (len(self.ids(w)[0]) for w in ("24h", "7d", "30d"))
        self.assertLess(n24, n7); self.assertLess(n7, n30)
        ts = [r[IX["t"]] for r in self.ids("30d")[0]]
        self.assertTrue(any(t < iso(days=20) for t in ts))
        self.assertFalse(any(t < iso(days=30) for t in ts))                     # nothing past the window

    def test_newest_first_and_base_wins_for_shared_ids(self):
        reset_hx(self.hist + [mk("n3", 4.5, s="from history")])
        rows, _ = self.ids("7d")
        ts = [r[IX["t"]] for r in rows]
        self.assertEqual(ts, sorted(ts, reverse=True))
        self.assertEqual([r for r in rows if r[0] == "n3"][0][IX["s"]], "summary")

    def test_caps_keep_the_last_day_then_the_highest_ranks(self):
        big = [mk("b%d" % i, 30.5 + (i % 600), rank=i % 11) for i in range(6000)]
        reset_hx(big)
        with mock.patch.dict(heat3.CAPS, {"7d": 1000, "30d": 2000}):
            r7, _ = heat3.window_rows(self.base, heat3.COLS, "7d")
            r30, _ = heat3.window_rows(self.base, heat3.COLS, "30d")
        self.assertEqual(len(r7), 1000); self.assertEqual(len(r30), 2000)
        self.assertEqual(sum(1 for r in r7 if r[IX["t"]] >= iso(days=1)), 20)    # the live day is never cut
        kept = {r[0] for r in r7}
        top = [r[0] for r in big if r[IX["r"]] == 10 and r[IX["t"]] >= iso(hours=160)]
        self.assertTrue(top and all(i in kept for i in top))                      # every top-rank story inside the window survives the cap
        low = [r[0] for r in big if r[IX["r"]] == 0 and r[IX["t"]] >= iso(hours=160)]
        self.assertFalse(any(i in kept for i in low))

    def test_history_not_ready_is_reported_not_faked(self):
        reset_hx([], ok=False, building=True)
        rows, info = heat3.window_rows(self.base, heat3.COLS, "30d")
        self.assertFalse(info["history"]["ready"]); self.assertTrue(info["history"]["building"])
        self.assertEqual(len(rows), 25)                                         # the base rows still show while it builds

class Payload(unittest.TestCase):
    def setUp(self):
        _p = mock.patch.dict(os.environ, {"BN_WIRE_STRICT": "0", "BN_MAP_STRICT": "0"}); _p.start(); self.addCleanup(_p.stop)   # synthetic headlines: the strict gate has its own tests (test_wire_strict)
        reset_hx([mk("h%d" % i, 6 * i + 3.5) for i in range(160)])
        self.body = {"source": "wire", "cols": ["id", "lat", "lon", "rank", "cat", "t", "title", "place", "prec", "watch", "src", "url", "cc", "fam"], "rows": []}
        base = [mk("n%d" % i, 0.5 + i) for i in range(500)]
        self.v = {"cols": heat3.COLS, "rows": base, "counts": {"wire_total": 500, "mapped": 500, "excluded_no_location": 0}, "generated": iso(), "warming": False}
        self.p = [mock.patch.object(signal_map, "heat_payload", lambda force=False: self.body),
                  mock.patch.object(heat3, "convert", lambda body: dict(self.v)),
                  mock.patch.object(heat3, "wire_fill", lambda known: []),
                  mock.patch.object(heat3, "hist_kick", lambda force=False, use=False: None)]
        for p in self.p: p.start()
        heat3._C.update({"src": None, "v": None, "hv": 0, "hr": 0, "older": None})

    def tearDown(self):
        for p in self.p: p.stop()
        heat3._C.update({"src": None, "v": None, "hv": 0, "hr": 0, "older": None})

    def test_win_param_changes_the_answer(self):
        n = {w: len(heat3.payload({"win": [w]})["rows"]) for w in ("24h", "7d", "30d")}
        self.assertLess(n["24h"], n["7d"]); self.assertLess(n["7d"], n["30d"])
        out = heat3.payload({"win": ["30d"]})
        self.assertEqual(out["win"], "30d"); self.assertFalse(out["partial"]); self.assertEqual(out["counts"]["window"], "30d")
        self.assertTrue(out["history"]["ready"])

    def test_old_rows_travel_without_summaries_new_ones_keep_theirs(self):
        out = heat3.payload({"win": ["30d"]})
        for r in out["rows"]:
            if r[IX["t"]] < iso(days=1): self.assertEqual(r[IX["s"]], "")
            else: self.assertEqual(r[IX["s"]], "summary")

    def test_partial_until_history_is_ready_then_token_changes(self):
        reset_hx([], ok=False, building=True)
        a = heat3.payload({"win": ["7d"]})
        self.assertTrue(a["partial"]); self.assertEqual(len(a["rows"]), len([r for r in self.v["rows"] if r[IX["t"]] >= iso(days=7)]))
        same = heat3.payload({"win": ["7d"], "v": [a["v"]]})
        self.assertTrue(same.get("same")); self.assertTrue(same["partial"])
        reset_hx([mk("h%d" % i, 6 * i + 3.5) for i in range(160)])
        b = heat3.payload({"win": ["7d"], "v": [a["v"]]})
        self.assertFalse(b.get("same")); self.assertFalse(b["partial"]); self.assertGreater(len(b["rows"]), len(a["rows"]))


    def test_concurrent_requests_build_the_payload_once(self):
        import threading
        calls = []
        def slow(body): calls.append(1); time.sleep(0.3); return dict(self.v)
        with mock.patch.object(heat3, "convert", slow):
            outs = []
            ts = [threading.Thread(target=lambda: outs.append(heat3.payload({"win": ["24h"]}))) for _ in range(6)]
            for t in ts: t.start()
            for t in ts: t.join(10)
        self.assertEqual(len(outs), 6); self.assertEqual(len(calls), 1)         # a cold node answers every waiting poll from one build

    def test_24h_is_never_partial(self):
        out = heat3.payload({"win": ["24h"]})
        self.assertFalse(out["partial"])
        self.assertEqual(out["win"], "24h")

    def test_unknown_window_falls_back_to_24h(self):
        self.assertEqual(heat3.payload({"win": ["today"]})["win"], "24h")

class HistoryBuild(unittest.TestCase):
    def test_build_places_located_stories_and_skips_the_rest(self):
        items = [wire_item("a", 5.5), wire_item("b", 24 * 12 + .5), wire_item("c", 24 * 25 + .5), wire_item("old", 24 * 45 + .5),
                 wire_item("n1", 30.5, loc="Not listed"), wire_item("n2", 30.5, loc="Global")]
        with mock.patch.object(heat3, "_wire_hist_items", lambda days, limit=None, deadline=None: iter(items)):
            rows, scanned, ms = heat3.hist_build(30)
        ids = [r[0] for r in rows]
        self.assertEqual(ids, ["a", "b", "c"])                                   # newest first, 45-day-old and location-less stories dropped
        self.assertEqual(scanned, 6)

    def test_kick_builds_in_the_background_and_caches(self):
        reset_hx([], ok=False)
        with heat3._HX_LK: heat3._HX["t"] = 0.0
        calls = []
        def fake(days=None, now=None): calls.append(1); return [mk("z", 50)], 1, 3
        with mock.patch.object(heat3, "hist_build", fake):
            heat3.hist_kick(force=True)
            for _ in range(100):
                if heat3.hist_state()["ok"] and not heat3.hist_state()["building"]: break
                time.sleep(0.02)
            st = heat3.hist_state()
            self.assertTrue(st["ok"]); self.assertEqual(len(st["rows"]), 1)
            heat3.hist_kick(use=True); time.sleep(0.1)                            # fresh cache: no second build
            self.assertEqual(len(calls), 1)
            with heat3._HX_LK: heat3._HX["t"] = time.time() - heat3.HX_TTL - 5; heat3._HX["used"] = 0.0
            heat3.hist_kick(); time.sleep(0.1)                                    # stale but nobody asked for 7 d / 30 d lately: left alone
            self.assertEqual(len(calls), 1)
            heat3.hist_kick(use=True)                                              # somebody did: rebuilt
            for _ in range(100):
                if len(calls) == 2 and not heat3.hist_state()["building"]: break
                time.sleep(0.02)
            self.assertEqual(len(calls), 2)

    def test_failed_build_is_reported_and_retried_soon(self):
        reset_hx([], ok=False)
        def boom(days=None, now=None): raise RuntimeError("db locked")
        with mock.patch.object(heat3, "hist_build", boom):
            heat3.hist_kick(force=True)
            for _ in range(100):
                if not heat3.hist_state()["building"] and heat3.hist_state()["err"]: break
                time.sleep(0.02)
        st = heat3.hist_state(); self.assertFalse(st["ok"]); self.assertIn("db locked", st["err"])


class StoredHistory(unittest.TestCase):
    """The real read path: hub stories stored in wire_hub.db come back for 7 d and 30 d, with the window boundary respected."""
    def setUp(self):
        import json, sqlite3, tempfile, wire_hub, wire_timeline as WT
        self.WT = WT; self.old = (WT.DB, WT.HUB_DB)
        d = tempfile.mkdtemp(); self.db = os.path.join(d, "blackout.db"); self.hub = os.path.join(d, "wire_hub.db")
        ddl = [x for x in wire_hub._SCHEMA if "clusters" in x][0]
        for p in (self.db, self.hub):
            c = sqlite3.connect(p); c.execute(ddl); c.commit(); c.close()
        c = sqlite3.connect(self.hub)
        self.ages = {"h-00000000000000": 2.5, "h-00000000000001": 30.5, "h-00000000000002": 24 * 5 + .5, "h-00000000000003": 24 * 12 + .5, "h-00000000000004": 24 * 28 + .5, "h-00000000000005": 24 * 40 + .5}
        for cid, h in self.ages.items():
            c.execute("INSERT INTO clusters(cluster_id,title,category,location,lat,lon,event_time,first_seen,updated,score,confidence,n_items,n_families,families,links,watchlist,brief,rank,eff_families) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (cid, "Wildfire forces evacuations near Phoenix " + cid[-2:], "natural disaster", "Phoenix, AZ, USA", 33.45, -112.07,
                      iso(hours=h), iso(hours=h), iso(hours=h), 50, "high", 1, 1, "[]", json.dumps([{"source": "NWS", "url": "https://e.x/" + cid}]), 1, "", 5, 1))
        c.commit(); c.close()
        WT.DB, WT.HUB_DB = self.db, self.hub

    def tearDown(self):
        self.WT.DB, self.WT.HUB_DB = self.old

    def test_windows_return_progressively_older_stored_stories(self):
        rows, scanned, _ = heat3.hist_build(30)
        got = {r[0]: r[IX["t"]] for r in rows}
        self.assertNotIn("h-00000000000005", got)                                 # 40 days old: outside the 30-day window
        self.assertEqual(set(got), {"h-00000000000000", "h-00000000000001", "h-00000000000002", "h-00000000000003", "h-00000000000004"})
        reset_hx(rows)
        n = {w: len(heat3.window_rows([], heat3.COLS, w)[0]) for w in ("24h", "7d", "30d")}
        self.assertEqual(n, {"24h": 0, "7d": 3, "30d": 5})      # 24 h reads only the base feed; 7 d has 2 h / 30 h / 5 d; 30 d adds 12 d and 28 d


class DepthStore(unittest.TestCase):
    """The public node's 7 d / 30 d history lives in wire_depth.db (live + archive mirror + 60/150 days of feeds).
    hist_build must read it, and 24h / 7d / 30d must each return only their window, with 24h < 7d < 30d."""
    def setUp(self):
        import json, sqlite3, tempfile, wire_depth as WD
        self.WD = WD
        self.old_db = WD.DB
        WD.DB = os.path.join(tempfile.mkdtemp(), "wire_depth.db")
        c = sqlite3.connect(WD.DB)
        c.execute("CREATE TABLE items(id TEXT PRIMARY KEY, t TEXT NOT NULL, k TEXT, g TEXT, r INTEGER, src TEXT, sid TEXT, tkey TEXT, "
                  "gen INTEGER DEFAULT 0, at REAL, j TEXT, row TEXT, en INTEGER DEFAULT 1)")
        def put(cid, hours, loc="Phoenix, AZ, USA"):
            it = wire_item(cid, hours, loc=loc)
            c.execute("INSERT INTO items(id, t, k, g, r, src, j) VALUES (?,?,?,?,?,?,?)",
                      (cid, it["t"], it["k"], it["g"], it["r"], "hist", json.dumps(it)))
        # 12 h / 3 d / 10 d / 20 d sit well inside 24h / 7d / 30d; 40 d is past 30d; two unlocated rows must drop
        put("d12h", 12.5); put("d3d", 24 * 3 + 0.5); put("d10d", 24 * 10 + 0.5); put("d20d", 24 * 20 + 0.5)
        put("d40d", 24 * 40 + 0.5)
        put("dnoloc", 24 * 5 + 0.5, loc=""); put("dglobal", 24 * 5 + 0.5, loc="Global")
        c.commit(); c.close()
        self._live = heat3._wire_hist_items
        heat3._wire_hist_items = lambda *a, **k: iter(())          # this test is about the depth store alone

    def tearDown(self):
        self.WD.DB = self.old_db
        heat3._wire_hist_items = self._live
        reset_hx([])

    def test_hist_build_reads_located_depth_rows_inside_30d(self):
        rows, scanned, ms = heat3.hist_build(30)
        got = {r[0]: r[IX["t"]] for r in rows}
        self.assertEqual(set(got), {"d12h", "d3d", "d10d", "d20d"})
        self.assertNotIn("d40d", got)            # older than 30 days
        self.assertNotIn("dnoloc", got)
        self.assertNotIn("dglobal", got)
        self.assertLess(ms, 2000)
        self.assertGreaterEqual(scanned, 4)

    def test_24h_lt_7d_lt_30d_across_full_windows(self):
        # 24h is the live base plus history inside the last day; 7d / 30d add the rest of the depth store
        rows, _, _ = heat3.hist_build(30)
        reset_hx(rows)
        base = [mk("live1", 2.5), mk("live2", 8.5)]
        n = {w: len(heat3.window_rows(base, heat3.COLS, w)[0]) for w in ("24h", "7d", "30d")}
        self.assertLess(n["24h"], n["7d"])
        self.assertLess(n["7d"], n["30d"])
        self.assertEqual(n, {"24h": 3, "7d": 4, "30d": 6})     # live 2 + 12h hist; +3d; +10d +20d
        r7 = heat3.window_rows(base, heat3.COLS, "7d")[0]
        ts7 = [r[IX["t"]] for r in r7]
        self.assertTrue(all(t >= iso(days=7) for t in ts7))
        self.assertTrue(any(t < iso(days=2) for t in ts7))      # the 3-day story is in 7d
        self.assertFalse(any(t < iso(days=7) for t in ts7))
        r30 = heat3.window_rows(base, heat3.COLS, "30d")[0]
        ts30 = [r[IX["t"]] for r in r30]
        self.assertTrue(any(t < iso(days=15) for t in ts30))    # the 20-day story is in 30d
        self.assertFalse(any(t < iso(days=30) for t in ts30))
        self.assertEqual(len(r7), len({r[0] for r in r7}))
        self.assertEqual(len(r30), len({r[0] for r in r30}))

    def test_already_placed_rows_across_the_window_are_not_starved_by_today(self):
        # a large same-day pile (the live mirror) must not hide 7 d / 30 d rows; items with a label but no coordinates are skipped
        import json, sqlite3
        c = sqlite3.connect(self.WD.DB)
        for i in range(800):
            it = wire_item("today%d" % i, 0.5 + (i % 20) / 10)
            c.execute("INSERT INTO items(id, t, k, g, r, src, j) VALUES (?,?,?,?,?,?,?)",
                      (it["id"], it["t"], it["k"], it["g"], it["r"], "live", json.dumps(it)))
        nolat = wire_item("nolat", 24 * 4 + 0.5)
        nolat.pop("lat", None); nolat.pop("lon", None)
        c.execute("INSERT INTO items(id, t, k, g, r, src, j) VALUES (?,?,?,?,?,?,?)",
                  (nolat["id"], nolat["t"], nolat["k"], nolat["g"], nolat["r"], "hist", json.dumps(nolat)))
        c.commit(); c.close()
        t0 = time.time()
        rows, scanned, ms = heat3.hist_build(30)
        self.assertLess(time.time() - t0, 4.0)
        ids = {r[0] for r in rows}
        self.assertIn("d12h", ids); self.assertIn("d3d", ids); self.assertIn("d10d", ids); self.assertIn("d20d", ids)
        # labelled-but-unplaced rows may be geocoded on a later pass when the located set is still shallower than 30 d
        self.assertGreater(len(rows), 800)
        reset_hx(rows)
        n = {w: len(heat3.window_rows([mk("live1", 2.5)], heat3.COLS, w)[0]) for w in ("24h", "7d", "30d")}
        self.assertLess(n["24h"], n["7d"])
        self.assertLess(n["7d"], n["30d"])
        r7 = heat3.window_rows([], heat3.COLS, "7d")[0]
        r30 = heat3.window_rows([], heat3.COLS, "30d")[0]
        self.assertTrue(any(r[0] == "d3d" for r in r7))
        self.assertTrue(any(r[0] == "d20d" for r in r30))
        self.assertFalse(any(r[0] == "d20d" for r in r7))

    def test_missing_or_disabled_store_is_a_noop(self):
        self.WD.DB = "/tmp/no-such-wire-depth-t446.db"
        self.assertEqual(list(heat3._depth_hist_items(30, 100, time.time() + 5)), [])
        self.assertEqual(heat3._depth_rowcount(), 0)
        with mock.patch.dict(os.environ, {"BN_WIRE_DEPTH": "0"}):
            self.WD.DB = self.WD.DB  # keep missing path; env kill must win even if a file existed
            self.assertEqual(list(heat3._depth_hist_items(30, 100, time.time() + 5)), [])

    def test_streams_many_rows_quickly_without_fetchall(self):
        import json, sqlite3, inspect
        src = inspect.getsource(heat3._depth_hist_items)
        self.assertIn("fetchmany", src)
        self.assertNotIn("fetchall(", src)
        c = sqlite3.connect(self.WD.DB)
        for i in range(400):
            it = wire_item("bulk%d" % i, 24 * 2 + (i % 200) + 0.5)     # 2-10 days old, inside 30d, mostly inside 7d
            c.execute("INSERT INTO items(id, t, k, g, r, src, j) VALUES (?,?,?,?,?,?,?)",
                      (it["id"], it["t"], it["k"], it["g"], it["r"], "hist", json.dumps(it)))
        c.commit(); c.close()
        t0 = time.time()
        rows, scanned, ms = heat3.hist_build(30)
        self.assertLess(time.time() - t0, 3.0)
        self.assertGreater(len(rows), 300)
        reset_hx(rows)
        n24, n7, n30 = (len(heat3.window_rows([], heat3.COLS, w)[0]) for w in ("24h", "7d", "30d"))
        self.assertLess(n24, n7)
        self.assertLessEqual(n7, n30)
        self.assertTrue(n7 >= 200)


class Client(unittest.TestCase):
    def test_client_fetches_the_matching_window_and_handles_partial(self):
        with open(os.path.join(APP, "signal_map_static", "map3.js"), encoding="utf-8") as f: js = f.read()
        self.assertIn('"?win=" + encodeURIComponent(win)', js)                    # load() sends the selected window
        self.assertIn("needFetch(st.time)", js)                                   # 7d / 30d fetch when not yet held
        self.assertIn("!j.partial", js)                                           # an incomplete read is never remembered as done
        self.assertIn("histRetry", js); self.assertIn("m3-busy", js)
        self.assertIn("function setTime", js)
        self.assertIn('setTime(b.getAttribute("data-ft")', js)                    # Filters Time calls setTime directly
        self.assertNotIn("t.click()", js)
        self.assertIn("#m3_ftime button[data-ft]", js)
        self.assertIn("#m3_time button[data-v]", js)
        self.assertIn("function paintKinds", js)
        self.assertIn("most recent and highest rank", js)
        with open(os.path.join(APP, "signal_map_static", "map3.css"), encoding="utf-8") as f: css = f.read()
        self.assertIn(".m3-busy", css)


class ShallowHistory(unittest.TestCase):
    """A located-only depth pass of the last day or two must not be treated as a finished 7 d / 30 d / All (Matt 4 Dec 2026)."""

    def tearDown(self):
        reset_hx([], ok=False)

    def test_hist_covers_needs_the_window_not_just_a_36h_pool(self):
        shallow = [mk("s%d" % i, 2 + i) for i in range(10)]          # last ~12 h
        self.assertFalse(heat3.hist_covers(shallow, 7))
        self.assertFalse(heat3.hist_covers(shallow, 30))
        deep = [mk("d%d" % i, 24 * i + 3) for i in range(32)]         # about a month
        self.assertTrue(heat3.hist_covers(deep, 7))
        self.assertTrue(heat3.hist_covers(deep, 30))

    def test_payload_stays_partial_when_history_is_shallower_than_the_window(self):
        reset_hx([mk("s%d" % i, 2 + i * 0.5) for i in range(20)], ok=True, building=False)
        body = {"source": "wire", "cols": ["id", "lat", "lon", "rank", "cat", "t", "title", "place", "prec", "watch", "src", "url", "cc", "fam"], "rows": []}
        base = [mk("n%d" % i, 0.5 + i) for i in range(20)]
        v = {"cols": heat3.COLS, "rows": base, "counts": {"wire_total": 20, "mapped": 20, "excluded_no_location": 0}, "generated": iso(), "warming": False}
        patches = [mock.patch.object(signal_map, "heat_payload", lambda force=False: body),
                   mock.patch.object(heat3, "convert", lambda body: dict(v)),
                   mock.patch.object(heat3, "wire_fill", lambda known: []),
                   mock.patch.object(heat3, "hist_kick", lambda force=False, use=False: None)]
        for p in patches: p.start()
        try:
            heat3._C.update({"src": None, "v": None, "hv": 0, "hr": 0, "older": None})
            out = heat3.payload({"win": ["30d"]})
            self.assertTrue(out["partial"], "a 36 h pool must stay partial for 30 d so the client keeps retrying")
            out7 = heat3.payload({"win": ["7d"]})
            self.assertTrue(out7["partial"])
        finally:
            for p in patches: p.stop()
            heat3._C.update({"src": None, "v": None, "hv": 0, "hr": 0, "older": None})

    def test_hist_build_still_reads_live_when_depth_is_only_the_last_day(self):
        # depth has already-placed rows for the last ~20 h; live/archive still has 8-20 day stories
        depth = [wire_item("d%d" % i, 2 + i) for i in range(8)]
        live = [wire_item("l7", 24 * 8 + 0.5), wire_item("l20", 24 * 20 + 0.5)]
        with mock.patch.object(heat3, "_depth_hist_items", lambda days, limit=None, deadline=None, require_lat=True: iter(depth if require_lat else [])), \
             mock.patch.object(heat3, "_wire_hist_items", lambda days, limit=None, deadline=None: iter(live)), \
             mock.patch.object(heat3, "_depth_rowcount", lambda: 8):
            rows, scanned, ms = heat3.hist_build(30)
        ids = [r[0] for r in rows]
        self.assertTrue(any(i.startswith("d") for i in ids))
        self.assertIn("l7", ids)
        self.assertIn("l20", ids)
        self.assertFalse(heat3.hist_covers([mk("d0", 2)], 30))
        self.assertTrue(heat3.hist_covers(rows, 7))

    def test_30d_cap_keeps_stories_older_than_7_days(self):
        # enough high-rank 2-6 day stories to fill a small cap; older 20-day rows must still appear on 30 d
        mid = [mk("m%d" % i, 24 * 3 + i, rank=10) for i in range(80)]
        older = [mk("o%d" % i, 24 * 20 + i, rank=4) for i in range(40)]
        reset_hx(mid + older)
        with mock.patch.dict(heat3.CAPS, {"7d": 50, "30d": 90, "all": 90}):
            r7, _ = heat3.window_rows([], heat3.COLS, "7d")
            r30, _ = heat3.window_rows([], heat3.COLS, "30d")
        self.assertEqual(len(r7), 50)
        self.assertEqual(len(r30), 90)
        self.assertTrue(any(r[0].startswith("o") for r in r30), "30 d must keep some stories older than 7 d when the cap is tight")
        self.assertFalse(any(r[0].startswith("o") for r in r7))

if __name__ == "__main__":
    unittest.main()
