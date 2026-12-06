"""CD-108 bulk feed fetcher: kill switch, multilingual relevance, spam guard, truncated feeds, shard pull, JSON-safe items."""
import json, os, sys, threading, unittest, importlib
from datetime import datetime, timezone, timedelta
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from unittest import mock
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "worker_src")); sys.path.insert(1, HERE)
os.environ.setdefault("BN_WEB_ONLY", "0")
import scanner as S  # noqa: E402
import sources_bulk as B  # noqa: E402
import ml_classify as ML  # noqa: E402

def rss(items):
    now = datetime.now(timezone.utc)
    body = "".join(f"<item><title>{t}</title><link>https://ex.com/{i}</link><guid>g{i}-{abs(hash(t))}</guid>"
                   f"<pubDate>{(now - timedelta(hours=1)).strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate></item>" for i, t in enumerate(items))
    return f"<?xml version='1.0'?><rss><channel><title>x</title>{body}</channel></rss>".encode()

class Bulk(unittest.TestCase):
    def setUp(self):
        B._SEEN.clear(); B._TITLES.clear(); B._GRAMDOM.clear(); B._BUF.clear()

    def test_kill_switch_removes_the_source(self):
        with mock.patch.dict(os.environ, {"BN_BULK": "0"}):
            self.assertFalse(B.enabled()); self.assertEqual(B.sources(), [])
        self.assertTrue(B.enabled()); self.assertEqual(len(B.sources()), 1)

    def test_multilingual_incidents_pass_and_noise_fails(self):
        self.assertEqual(ML.classify("Terremoto de magnitud 6,1 sacude el sur de Perú"), "natural disaster")
        self.assertEqual(ML.classify("Обстрел Харькова: двое погибших"), "war/conflict")
        self.assertEqual(ML.classify("地震 震度5強 福島県"), "natural disaster")
        self.assertIsNone(ML.classify("Real Madrid gana el partido de liga"))
        self.assertIsNone(ML.classify("Receta de tarta de manzana"))

    def test_items_keep_incidents_drop_trivia_and_are_json_safe(self):
        rows = S.rss_items(rss(["Flood forces 2,000 to evacuate in Valencia", "Ten best cheesecake recipes", "Inondations : 2000 évacués dans le Var"]))
        out = B._items({"url": "https://news.example.fr/feed/", "site": "Ex", "cc": "FR"}, rows)
        titles = [o["title"] for o in out]
        self.assertTrue(any("Valencia" in t for t in titles)); self.assertFalse(any("cheesecake" in t.lower() for t in titles))
        self.assertFalse(any("Inondations" in t for t in titles))   # multilingual path is off by default (BN_BULK_ML=0)
        with mock.patch.object(B, "ML", ML), mock.patch.object(B, "STRICT_ON", False), mock.patch.dict(B._TITLES if isinstance(B._TITLES, dict) else {}, {}):
            B._TITLES.clear() if hasattr(B._TITLES, "clear") else None
            out2 = B._items({"url": "https://news2.example.fr/feed/", "site": "Ex2", "cc": "FR"}, rows)
            self.assertTrue(any("Inondations" in o["title"] for o in out2))
        json.dumps(out, default=str)
        for o in out: self.assertFalse(o["official"]); self.assertIn(o["category"], ("natural disaster",))

    def test_sport_and_labour_strikes_are_noise(self):
        rows = S.rss_items(rss(["Barnard Castle FC shine in win despite blackout", "York bus strikes: updated travel options", "Gunmen killed 3 villagers in attack in Ebonyi State"]))
        titles = [o["title"] for o in B._items({"url": "https://ng.example.com/feed/", "site": "Ex3", "cc": "NG"}, rows)]
        self.assertEqual(titles, ["Gunmen killed 3 villagers in attack in Ebonyi State"])

    def test_strict_filter_keeps_incidents_drops_off_topic(self):
        import bulk_strict as ST
        for t in ("26 killed in smoke-filled tunnel after truck catches fire in China's Fujian province", "Gas pipeline explosion kills two, injures three at Kerala temple",
                  "Tornado Warning issued for Broken Bow and Hochatown, Oklahoma, until 5 p.m. CST", "Two teenagers injured in Warner Robins drive-by shooting, police say"):
            self.assertTrue(ST.strict(t), t)
        for t in ("Barnard Castle FC shine in win despite blackout", "Your Official Reminder of Who Killed Abby on 'The Hunting Wives'",
                  "Wildfire smoke exposure may be linked to increased breast cancer risk", "Attack on Titan 3 erscheint am 10. Dezember für alle Plattformen",
                  "Marchers cross Brooklyn Bridge for chef who died after subway attack", "CANCELLED | BREAKING: Tornado Warning issued for portions of Muscogee county",
                  "Cyberattack Nightmare: Is America Ready for Code Black?", "Dozens of rescued horses return home to Tijuana River Valley after midnight flood",
                  "Nuklearexperte zur Explosion in russischer Atomanlage Sarow", "Female tiger cub killed in suspected territorial conflict in Tiger Reserve",
                  "We've Forgotten Core Truths on Islam and the Workplace Violence Cover-Up", "Little information included in FDA report about E. coli outbreak", "Woke Is Back: The Left's Attack on John Wayne Is Just the Beginning"):
            self.assertFalse(ST.strict(t), t)

    def test_bulk_only_cluster_caps_at_rank_6(self):
        rows = [{"title": "Massive explosion kills 40 in city centre, state of emergency declared", "category": "war/conflict", "family": f"f{i}"} for i in range(4)]
        r = S.rank_cluster(rows, [{"tier": "news", "bulk": True}] * 4, 90, "Medium", 4, False, True, True, {"news"})
        self.assertLessEqual(r, 6)
        r2 = S.rank_cluster(rows, [{"tier": "news", "bulk": True}] * 3 + [{"tier": "news"}], 90, "Medium", 4, False, True, True, {"news"})
        self.assertGreaterEqual(r2, r)

    def test_purge_removes_legacy_offtopic_bulk_items_only(self):
        import sqlite3
        c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
        c.execute("CREATE TABLE alerts(id TEXT, cluster_id TEXT, title TEXT, extra TEXT)"); c.execute("CREATE TABLE clusters(cluster_id TEXT)")
        rows = [("a", "k1", "Virtus Bologna, Hackett: orgoglioso di Pajola, Danilovic una leggenda", json.dumps({"bulk": True})),
                ("b", "k2", "26 killed in smoke-filled tunnel after truck catches fire in China", json.dumps({"bulk": True})),
                ("c", "k3", "Virtus Bologna wins again", json.dumps({"tier": "news"}))]
        c.executemany("INSERT INTO alerts VALUES(?,?,?,?)", rows); c.executemany("INSERT INTO clusters VALUES(?)", [("k1",), ("k2",), ("k3",)])
        with mock.patch.object(S, "rebuild_cluster", lambda c, cid: None):
            self.assertEqual(S.purge_bulk_offtopic(c), 1)
        self.assertEqual(sorted(r[0] for r in c.execute("SELECT id FROM alerts")), ["b", "c"])
        self.assertEqual(sorted(r[0] for r in c.execute("SELECT cluster_id FROM clusters")), ["k2", "k3"])

    def test_template_spam_across_domains_is_dropped(self):
        t = "A Nameless Hacker Stole My Therapy Notes and Now My Deepest Secrets Are Online Forever"
        kept = 0
        for d in ("a1.uk", "b2.nl", "c3.ca", "d4.de", "e5.com"):
            kept += len(B._items({"url": f"https://{d}/feed/"}, S.rss_items(rss([t + " " + d]))))
        self.assertLessEqual(kept, 3)

    def test_truncated_feed_keeps_whole_items(self):
        b = rss(["Storm kills 3 in Ohio", "Wildfire forces evacuations near Denver"])
        cut = b[: b.rfind(b"<item>") + 40]
        self.assertTrue(len(S.rss_items(B._trim(cut))) >= 1)

    def test_shard_pull_merges_items_and_survives_a_dead_shard(self):
        it = S.item("Ex", "ex.com", "bulk|1", "Earthquake shakes Lima, buildings damaged", "natural disaster", "https://ex.com/1", S.now(), base=5, official=False)
        payload = json.dumps({"items": [it], "last": 7, "since": 0, "stats": {"configured": 5000, "last": {"fetched": 5000, "ok": 4900, "cycle_s": 300}}}, default=str).encode()
        class R:
            def __init__(self, tok): self.tok = tok
            def raise_for_status(self):
                if self.tok != "t": raise RuntimeError("HTTP 403")
            def json(self): return json.loads(payload)
        def fake_get(url, params=None, headers=None, timeout=None):
            if "127.0.0.1:9" in url: raise ConnectionError("refused")
            return R((headers or {}).get("X-BN-Bulk-Token"))
        with mock.patch.object(B.requests, "get", fake_get), mock.patch.object(B, "_start", lambda: None):
            with mock.patch.object(B, "REMOTE", "http://shard.test"), mock.patch.object(B, "TOKEN", "t"):
                B._REMOTE_ST["since"] = 0
                out, note = B.drain()
                self.assertEqual([o["id"] for o in out], [it["id"]]); self.assertEqual(B._REMOTE_ST["since"], 7)
            with mock.patch.object(B, "REMOTE", "http://shard.test"), mock.patch.object(B, "TOKEN", "wrong"):
                out, note = B.drain(); self.assertEqual(out, [])
            with mock.patch.object(B, "REMOTE", "http://127.0.0.1:9"):
                out, note = B.drain(); self.assertEqual(out, [])

    def test_take_since_is_resumable(self):
        for i in range(3): B._BUF.append({"id": f"x{i}", "title": "t"})
        a, last = B.take_since(0); self.assertEqual(len(a), 3)
        b, last2 = B.take_since(last); self.assertEqual(b, []); self.assertEqual(last2, last)
        c, _ = B.take_since(0); self.assertEqual(len(c), 3)   # a lost response can be re-read

    # ---- CD-115 (Dec 6 2026): strict v2, bounded per-feed memory, THREAT bypass
    def test_strict_v2_has_zero_false_positives_on_labelled_headlines(self):
        import bulk_strict as ST
        fx = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "bulk_strict_labels_20261206.json"), encoding="utf-8"))
        rows = fx["train"] + fx["heldout"]
        self.assertGreaterEqual(len(rows), 600)
        fp = [r["t"] for r in rows if not r["y"] and ST.strict_v2(r["t"])]
        self.assertEqual(fp, [])
        self.assertLessEqual(len([r for r in fx["fresh"] + fx["live_0340"] + fx["live_0400"] if not r["y"] and ST.strict_v2(r["t"])]), 1)
        tp = sum(1 for r in rows if r["y"] and ST.strict_v2(r["t"])); pos = sum(1 for r in rows if r["y"])
        self.assertGreaterEqual(tp / pos, 0.70)      # v1 recall on the same set was ~0.36
        with mock.patch.dict(os.environ, {"BN_BULK_STRICT_V2": "0"}):
            self.assertEqual(ST.strict("Plane crashes into home near Phoenix airport"), ST.strict_v1("Plane crashes into home near Phoenix airport"))

    def test_wire_strict_leak_labels_never_pass_v2(self):
        import bulk_strict as ST
        fx = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "wire_strict_labels_20261205.json"), encoding="utf-8"))
        leaks = [x if isinstance(x, str) else x.get("title", "") for x in fx["leaks"]]
        self.assertEqual([t for t in leaks if ST.strict_v2(t)], [])

    def test_seen_memory_trims_oldest_instead_of_forgetting_everything(self):
        feed = {"url": "https://mem.example.com/feed/", "site": "Mem", "cc": "US"}
        with mock.patch.object(B, "SEEN_KEEP", 50):
            B._items(feed, S.rss_items(rss([f"Story number {i} about the council budget" for i in range(60)])))
            seen = B._SEEN[feed["url"]]
            self.assertEqual(len(seen), 50)
        with mock.patch.object(B, "SEEN_KEEP", 0):
            B._SEEN.clear(); B._items(feed, S.rss_items(rss([f"Story number {i} about the council budget" for i in range(401)])))
            self.assertEqual(len(B._SEEN[feed["url"]]), 0)   # legacy clear-at-400 behind BN_BULK_SEEN_KEEP=0

    def test_strict_v2_headline_without_threat_keyword_still_publishes(self):
        t = "Pedestrian fatally struck by SUV on Colonial Drive in Orlando"
        self.assertIsNone(B.THREAT.search(t))
        feed = {"url": "https://ny.example.com/feed/", "site": "NY", "cc": "US"}
        out = B._items(feed, S.rss_items(rss([t])))
        with mock.patch.object(B, "V2_BYPASS", False):
            B._SEEN.clear(); B._TITLES.clear(); off = B._items(feed, S.rss_items(rss([t])))
        self.assertEqual(off, [])
        self.assertEqual([(o["title"], o["category"]) for o in out], [(t, "other")])
        with mock.patch.object(B, "V2_OTHER", False):
            B._SEEN.clear(); B._TITLES.clear(); self.assertEqual(B._items(feed, S.rss_items(rss([t]))), [])

    def test_bulk_only_cluster_gets_rank_floor_so_it_is_not_background(self):
        rows = [{"title": "Pedestrian fatally struck by SUV on Colonial Drive in Orlando", "category": "other", "family": "f1"}]
        ex = [{"tier": "news", "bulk": True}]
        r = S.rank_cluster(rows, ex, 5, "Low", 1, False, True, False, {"news"})
        self.assertGreaterEqual(r, 2); self.assertLessEqual(r, 6)
        with mock.patch.dict(os.environ, {"BN_BULK_RANK_FLOOR": "0"}):
            self.assertLessEqual(S.rank_cluster(rows, ex, 5, "Low", 1, False, True, False, {"news"}), 1)
        r2 = S.rank_cluster(rows, [{"tier": "news"}], 5, "Low", 1, False, True, False, {"news"})   # non-bulk rows are unchanged
        self.assertLessEqual(r2, 1)

    def test_rerank_moves_background_bulk_clusters_to_the_wire_list(self):
        import tempfile
        tmpdb = os.path.join(tempfile.mkdtemp(), "t.db")
        with mock.patch.object(S, "DB", tmpdb):
            c = S.db()
        self._rerank_body(c)

    def _rerank_body(self, c):
        it = S.item("ex", "ex.com", "bulk|r1", "Pedestrian fatally struck by SUV on Colonial Drive in Orlando", "other", "https://ex.com/1", S.now(),
                    base=5, official=False, extra={"tier": "news", "bulk": True})
        with mock.patch.dict(os.environ, {"BN_BULK_RANK_FLOOR": "0"}):
            S.ingest_items(c, [it])
        self.assertEqual(c.execute("SELECT watchlist FROM clusters").fetchone()[0], 2)
        self.assertEqual(S.rerank_bulk_background(c), 1)
        self.assertEqual(c.execute("SELECT watchlist FROM clusters").fetchone()[0], 1)
        self.assertEqual(S.rerank_bulk_background(c), 0)

if __name__ == "__main__":
    unittest.main()
