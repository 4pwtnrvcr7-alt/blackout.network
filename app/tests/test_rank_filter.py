"""Dec 2 2026 (Matt pt328u): the colour-coded 0-10 rank multi-select on /wire and the Heat Map.
Run: cd app && python3 -m unittest tests.test_rank_filter -v"""
import os, re, sqlite3, sys, tempfile, unittest
os.environ["BN_WIRE_VALIDATE"] = "0"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_timeline as W
import rank_filter as RF
W.ADB_PATH = "/nonexistent/archive_off.db"


class Parse(unittest.TestCase):
    def test_rank_set_forms(self):
        self.assertEqual(W.rank_set("hi"), frozenset({7, 8, 9, 10}))
        self.assertEqual(W.rank_set("lo"), frozenset({0, 1, 2, 3}))
        self.assertEqual(W.rank_set("0"), frozenset({0}))            # rank 0 is a real rank, never falsy
        self.assertEqual(W.rank_set("0,5,10"), frozenset({0, 5, 10}))
        self.assertEqual(W.rank_set("4-6,9"), frozenset({4, 5, 6, 9}))
        self.assertEqual(W.rank_set("5+"), frozenset(range(5, 11)))
        self.assertEqual(W.rank_set(" 2 , 8 ,10 "), frozenset({2, 8, 10}))
        for nothing in (None, "", "nope", "11", "-3", "0-10", "0,1,2,3,4,5,6,7,8,9,10"):
            self.assertIsNone(W.rank_set(nothing), nothing)       # empty / invalid / all eleven -> no filter

    def test_norm_sev_precedence_and_canonical_form(self):
        self.assertEqual(W.norm_sev("hi"), "7,8,9,10")
        self.assertEqual(W.norm_sev(None, "10,0,5"), "0,5,10")
        self.assertEqual(W.norm_sev(None, None, "5"), "5,6,7,8,9,10")
        self.assertEqual(W.norm_sev(None, None, "0"), None)            # min_rank=0 is every rank
        self.assertEqual(W.norm_sev("lo", "8"), "8")                   # ranks wins over sev
        self.assertEqual(W.norm_sev("lo", None, "9"), "9,10")          # min_rank wins over sev
        self.assertEqual(W.norm_sev(None, None, "x"), None)
        self.assertEqual(W._pkey(None, None, 50, "", False, None, None, None, "hi", None, None, None),
                         W._pkey(None, None, 50, "", False, None, None, None, "7-10", None, None, None))   # one cache key

    def test_sql_clause(self):
        self.assertEqual(W._sev_clause("5+"), (" AND rank IS NOT NULL AND rank BETWEEN ? AND ?", [5, 10]))
        self.assertEqual(W._sev_clause("0,5,10"), (" AND rank IS NOT NULL AND rank IN (?,?,?)", [0, 5, 10]))
        self.assertEqual(W._sev_clause("0"), (" AND rank IS NOT NULL AND rank BETWEEN ? AND ?", [0, 0]))
        self.assertEqual(W._sev_clause(""), ("", []))


class Api(unittest.TestCase):
    """30 rows, rank i % 11, two categories (quake for even i, cyber for odd i), first_seen spread over Nov 2026."""
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        db = os.path.join(cls.d, "blackout.db"); c = sqlite3.connect(db)
        c.execute("""CREATE TABLE clusters (cluster_id TEXT, title TEXT, category TEXT, location TEXT, lat REAL, lon REAL, event_time TEXT, first_seen TEXT,
                     updated TEXT, score INT, confidence TEXT, n_items INT, n_families INT, families TEXT, links TEXT, watchlist INT, brief TEXT, rank INT)""")
        for i in range(30):
            cat, word = ("natural disaster", "Quake") if i % 2 == 0 else ("cyber", "Ransomware attack")
            c.execute("INSERT INTO clusters VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (f"{i:016x}", f"{word} number {i} in Japan", cat, "Japan", None, None,
                      None, f"2026-11-{1 + i % 28:02d}T{i % 24:02d}:00:00Z", None, 10, "High", 1, 1, '["official"]', '[{"source":"USGS","url":"https://usgs.gov/x"}]', 0, "WHAT: A thing.", i % 11))
        c.commit(); c.close()
        cls.old = (W.DB, W.HDB); W.DB = db; W.HDB = os.path.join(cls.d, "none.db")
        cls.expect = {r: sum(1 for i in range(30) if i % 11 == r) for r in range(11)}
    @classmethod
    def tearDownClass(cls): W.DB, W.HDB = cls.old
    def setUp(self): W._reset_caches()

    def get(self, **qs):
        code, body = W.handle_get("/api/wire_tl", {k: [v] for k, v in dict(limit="200", **qs).items()})
        self.assertEqual(code, 200, body)
        return body

    def ranks(self, body): return sorted(it["r"] for it in body["items"])

    def test_single_rank(self):
        b = self.get(ranks="5")
        self.assertEqual(set(self.ranks(b)), {5}); self.assertEqual(len(b["items"]), self.expect[5]); self.assertTrue(b["end"])

    def test_rank_zero_alone(self):
        b = self.get(ranks="0")
        self.assertEqual(set(self.ranks(b)), {0}); self.assertEqual(len(b["items"]), self.expect[0])

    def test_non_contiguous(self):
        for q, want in (("0,5,10", {0, 5, 10}), ("2,8,10", {2, 8, 10})):
            b = self.get(ranks=q)
            self.assertEqual(set(self.ranks(b)), want, q)
            self.assertEqual(len(b["items"]), sum(self.expect[r] for r in want), q)

    def test_non_contiguous_pages_without_gaps(self):
        seen, cur, n = [], None, 0
        while True:
            qs = {"ranks": "0,5,10", "limit": "2"}
            if cur: qs["before"] = cur
            code, b = W.handle_get("/api/wire_tl", {k: [v] for k, v in qs.items()})
            self.assertEqual(code, 200)
            self.assertTrue(all(it["r"] in (0, 5, 10) for it in b["items"]))
            seen += [it["id"] for it in b["items"]]; cur = b["next"]; n += 1
            if b["end"] or not cur or n > 20: break
        self.assertEqual(len(seen), len(set(seen)))
        self.assertEqual(len(seen), self.expect[0] + self.expect[5] + self.expect[10])

    def test_all_eleven_is_unfiltered(self):
        self.assertEqual(len(self.get(ranks="0,1,2,3,4,5,6,7,8,9,10")["items"]), 30)
        self.assertEqual(len(self.get(ranks="")["items"]), 30)

    def test_min_rank_backwards_compatible(self):
        b = self.get(min_rank="7")
        self.assertTrue(b["items"]); self.assertTrue(all(it["r"] >= 7 for it in b["items"]))
        self.assertEqual(len(b["items"]), sum(self.expect[r] for r in range(7, 11)))
        self.assertEqual(self.ids(self.get(min_rank="7")), self.ids(self.get(sev="hi")))
        self.assertEqual(self.ids(self.get(min_rank="7")), self.ids(self.get(ranks="7,8,9,10")))

    def ids(self, b): return sorted(it["id"] for it in b["items"])

    def test_legacy_sev_still_works(self):
        b = self.get(sev="mid")
        self.assertEqual(set(self.ranks(b)), {4, 5, 6})

    def test_combined_with_category(self):
        b = self.get(ranks="0,5,10", cats="cyber")
        self.assertTrue(b["items"])
        self.assertTrue(all(it["k"] == "cyber" and it["r"] in (0, 5, 10) for it in b["items"]))
        want = sum(1 for i in range(30) if i % 2 == 1 and i % 11 in (0, 5, 10))
        self.assertEqual(len(b["items"]), want)

    def test_combined_with_time(self):
        b = self.get(ranks="0,5,10", time="all")      # an unknown/broad window never drops rank matches
        self.assertTrue(all(it["r"] in (0, 5, 10) for it in b["items"]))
        b = self.get(ranks="2,8", time="1")           # fixtures are in Nov 2026; a 24 h window is empty or only matches
        self.assertTrue(all(it["r"] in (2, 8) for it in b["items"]))

    def test_pool_filter(self):
        it = {"r": 0, "h": "x", "k": "quake"}
        self.assertTrue(W._pool_item_ok(it, "", "0,5", None, None, None, None, None, None))
        self.assertFalse(W._pool_item_ok(dict(it, r=4), "", "0,5", None, None, None, None, None, None))
        self.assertFalse(W._pool_item_ok(dict(it, r=None), "", "0", None, None, None, None, None, None))
        self.assertTrue(W._pool_item_ok(dict(it, r=None), "", "", None, None, None, None, None, None))


class Markup(unittest.TestCase):
    def test_component(self):
        h = RF.html("x")
        self.assertEqual(re.findall(r'data-r="(\d+)"', h), [str(i) for i in range(11)])
        self.assertEqual(re.findall(r'data-p="(\w+)"', h), ["all", "5", "7"])
        self.assertIn('data-p="all" aria-pressed="true"', h)
        self.assertEqual(re.findall(r'class="bn-rkn" data-r="\d+" aria-pressed="(true|false)"', h), ["true"] * 11)
        self.assertEqual(len(RF.SEVC), 11)
        self.assertIn("border-radius:9999px!important", RF.CSS)
        self.assertNotRegex(RF.CSS, r"border-radius:(?!9999px|50%)\d")       # every button is a full pill
        for k in ("mount:mount", "fromURL:fromURL", "ranks=", "min_rank", '"sev"'): self.assertIn(k, RF.JS)

    def test_both_pages_use_it(self):
        js = open(os.path.join(os.path.dirname(W.__file__), "wire_timeline_static", "app.js"), encoding="utf-8").read()
        m3 = open(os.path.join(os.path.dirname(W.__file__), "signal_map_static", "map3.js"), encoding="utf-8").read()
        self.assertIn('BNRankFilter.mount($("tl_rkf")', js); self.assertIn('BNRankFilter.mount(g', m3)
        self.assertIn('rank_filter', open(os.path.join(os.path.dirname(W.__file__), "heat3.py"), encoding="utf-8").read())


class PoolEdge(unittest.TestCase):
    """A mixed rank set must not page past the pool's "all" scan edge using only the deeper high-rank scan."""
    def setUp(self):
        self.saved = dict(W._POOL); self.po = W.pool_on; W.pool_on = lambda: True
        mk = lambda i, t, r: {"id": f"{i:016x}", "t": t, "r": r, "h": f"Story {i}", "k": "quake", "g": "as", "src": [], "l": []}
        newest = [mk(i, f"2026-12-02T{10 + i:02d}:00:00Z", 3) for i in range(8)]          # the "all" scan (newest rows, rank 3)
        deep = [mk(100, "2024-05-11T05:00:00Z", 9)]                                         # the high-rank scan reaches back to 2024
        items = sorted(newest + deep, key=lambda it: it["t"], reverse=True)
        W._POOL.update(items=items, ready=True, edge_all=f"{newest[0]['t']}|{newest[0]['id']}", edge_hi="")
    def tearDown(self):
        W._POOL.clear(); W._POOL.update(self.saved); W.pool_on = self.po

    def test_mixed_set_stops_at_all_edge(self):
        out = W._page_from_pool(limit=50, sev="3,9")
        self.assertEqual({it["r"] for it in out["items"]}, {3})     # the 2024 rank-9 row is past the edge: SQLite serves it in order
        self.assertFalse(out["end"]); self.assertTrue(out["next"].startswith("2026-12-02T10:00:00Z"))

    def test_low_rank_not_in_pool_falls_through(self):
        self.assertIsNone(W._page_from_pool(limit=50, sev="0,9"))   # never "No signals match" from an empty pool slice

    def test_high_only_uses_the_deep_scan(self):
        out = W._page_from_pool(limit=50, sev="9")
        self.assertEqual([it["r"] for it in out["items"]], [9])

    def test_pool_payload_carries_edges(self):
        p = W.pool_payload()
        self.assertTrue(p["edge_all"].startswith("2026-12-02T10:00:00Z")); self.assertEqual(p["edge_hi"], "")


class Parity(unittest.TestCase):
    """Dec 2 2026 (Matt pt338u / pt339u, "same filter options for both, unless functionally inappropriate")."""
    @classmethod
    def setUpClass(cls):
        import heat3
        cls.d = tempfile.mkdtemp(); cls.old = (W.DB, W.HDB)
        W.DB = os.path.join(cls.d, "blackout.db"); W.HDB = os.path.join(cls.d, "none.db")
        cls.wire = W.page_html()
        cls.map = heat3.page({})
    @classmethod
    def tearDownClass(cls): W.DB, W.HDB = cls.old

    def test_time_chips_identical(self):
        w = re.findall(r'data-t="([^"]+)">([^<]+)</button>', re.search(r'id="tl_time".*?</div>', self.wire).group(0))
        m = re.findall(r'data-v="([^"]+)"[^>]*>([^<]+)</button>', re.search(r'id="m3_time".*?</div>', self.map).group(0))
        self.assertEqual(w, list(RF.TIMES)); self.assertEqual(m, list(RF.TIMES))

    def test_radius_chips_identical(self):
        w = re.findall(r'data-r="(\d+)">(\d+ mi)<', re.search(r'id="tl_rad".*?</div>', self.wire).group(0))
        m = re.findall(r'data-v="(\d+)"[^>]*>(\d+ mi)<', re.search(r'id="m3_rad".*?</div>', self.map).group(0))
        self.assertEqual(w, [(str(r), f"{r} mi") for r in RF.RADII]); self.assertEqual(m, w)

    def test_rank_filter_identical_and_labelled_rank(self):
        for html, el in ((self.wire, "tl_rkf"), (self.map, "m3_rkf")):
            blk = re.search(rf'id="{el}".*?</div></div>', html).group(0)
            self.assertEqual(re.findall(r'data-p="(\w+)"', blk), ["all", "5", "7"])
            self.assertEqual(re.findall(r'data-r="(\d+)"', blk), [str(i) for i in range(11)])
            self.assertIn('aria-label="Rank, 0 to 10. Pick any mix"', blk)
        self.assertIn(">Severity<", self.map)

    def test_same_sections_same_order(self):
        wk = [re.sub(r"<[^>]+>", "", x) for x in re.findall(r'<span class="tl-cg">([^<]+)</span>', self.wire)]
        mk = re.findall(r'<p class="m3-l">(\w+)', self.map)
        shared = ["Type", "Region", "Location", "Time", "Rank"]
        self.assertEqual([x for x in wk if x in shared], shared)
        # Dec 4 2026: /map Filters is Time, Severity and Type (Region/Location live on the Place sheet; Time also has a rail pop)
        self.assertIn("Time", mk); self.assertIn("Severity", mk); self.assertIn("Type", mk)
        self.assertIn("Region", mk)   # Region lives on the Place sheet
        self.assertLess(self.map.index('id="m3_tbtn"'), self.map.index('id="m3_time"'))

    def test_type_and_region_keys_identical(self):
        wk = [k for k, _, _ in W.CATS]; wr = [k for k, _ in W.REGIONS]
        self.assertEqual(re.findall(r'class="m3-c[^"]*" data-k="([^"]+)"', self.map), wk)
        self.assertEqual(re.findall(r'class="m3-c[^"]*" data-g="([^"]+)"', self.map), wr)
        self.assertIn('id="tl_alltypes"', self.wire); self.assertIn('id="tl_allregs"', self.wire)

    def test_time_tokens_reach_the_server(self):
        for tok in ("1h", "6h", "24h", "7d", "30d", "today", "1", "7"):
            self.assertIsNotNone(W._time_cut(tok), tok)
        self.assertIsNone(W._time_cut("all")); self.assertIsNone(W._time_cut(""))
        import datetime as D
        cut = D.datetime.strptime(W._time_cut("1h"), "%Y-%m-%dT%H:%M:%SZ")
        self.assertLess(abs((D.datetime.utcnow() - cut).total_seconds() - 3600), 5)

    def test_shared_chip_css_is_all_pills(self):
        css = RF.CSS
        self.assertIn("body .tl-sheet .tl-chip", css); self.assertIn("body .m3-panel .m3-c", css); self.assertIn("body .m3-panel .m3-seg button", css)
        self.assertNotRegex(css, r"border-radius:(?!9999px|50%)\d")
        self.assertNotIn(".tl-loc input,.tl-hd", open(os.path.join(os.path.dirname(W.__file__), "wire_timeline_static", "app.css")).read())   # the ZIP field is a pill now

    def test_url_keys_shared(self):
        for k in ("types", "regions", "time", "ranks"): self.assertIn(k, RF.JS)
        js = open(os.path.join(os.path.dirname(W.__file__), "wire_timeline_static", "app.js"), encoding="utf-8").read()
        m3 = open(os.path.join(os.path.dirname(W.__file__), "signal_map_static", "map3.js"), encoding="utf-8").read()
        self.assertIn("BNFilterURL.read()", js); self.assertIn("BNFilterURL.read()", m3)
        self.assertIn("writeURL()", js); self.assertIn("writeURL();", m3)



class RankClick(unittest.TestCase):
    """All lights 0-10; deselecting one while All is on leaves the other ten and drops All (Matt 4 Dec 2026)."""

    def _js(self):
        start = RF.JS.find("function allRanks")
        end = RF.JS.find("function fromURL")
        self.assertGreater(start, 0)
        self.assertGreater(end, start)
        return RF.JS[start:end]

    def _next(self, current, action):
        import json, subprocess, textwrap
        src = self._js()
        script = textwrap.dedent("""
            %s
            const got = nextRanks(%s, %s);
            process.stdout.write(JSON.stringify(got));
        """) % (src, json.dumps(current), json.dumps(action))
        out = subprocess.check_output(["node", "-e", script], text=True)
        return json.loads(out)

    def test_all_is_every_rank_and_fmt_stays_empty(self):
        self.assertEqual(self._next([], {"type": "all"}), list(range(11)))
        self.assertIn("function isAll", RF.JS)
        self.assertIn("nextRanks:nextRanks", RF.JS)
        # fmt writes no ?ranks= for All (empty or all eleven)
        import json, subprocess, textwrap
        src = self._js()
        script = textwrap.dedent("""
            %s
            process.stdout.write(JSON.stringify([fmt([]), fmt([0,1,2,3,4,5,6,7,8,9,10]), fmt([5,6,7,8,9,10])]));
        """) % src
        out = json.loads(subprocess.check_output(["node", "-e", script], text=True))
        self.assertEqual(out, ["", "", "5,6,7,8,9,10"])

    def test_deselect_one_from_all_leaves_the_other_ten(self):
        got = self._next(list(range(11)), {"type": "chip", "n": 3})
        self.assertEqual(got, [i for i in range(11) if i != 3])
        self.assertNotIn(3, got)
        # same from the empty All state
        self.assertEqual(self._next([], {"type": "chip", "n": 3}), got)

    def test_turning_every_chip_on_returns_to_all(self):
        ten = [i for i in range(11) if i != 3]
        self.assertEqual(self._next(ten, {"type": "chip", "n": 3}), list(range(11)))

    def test_last_chip_off_returns_to_all(self):
        self.assertEqual(self._next([7], {"type": "chip", "n": 7}), list(range(11)))

    def test_five_plus_and_seven_plus_still_select_a_run(self):
        self.assertEqual(self._next([], {"type": "preset", "p": "5"}), list(range(5, 11)))
        self.assertEqual(self._next([], {"type": "preset", "p": "7"}), list(range(7, 11)))
        # tapping the lit preset returns to All (all eleven)
        self.assertEqual(self._next(list(range(5, 11)), {"type": "preset", "p": "5"}), list(range(11)))


if __name__ == "__main__":
    unittest.main()
