"""Story groups never span more than 24 h (Matt t183u, Dec 1 2026). Clustering only; rank_cluster / BOOST_RX untouched.
Run: cd app && NEWSLETTER_NO_WORKER=1 python3 -m unittest tests.test_cluster_cap -v
"""
from __future__ import annotations

import json
import sqlite3
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import scanner as S

T0 = datetime(2026, 11, 28, 1, 57, tzinfo=timezone.utc)
TITLES = ["Zelenskyy We will respond to Russian strikes our military given orders",
          "Zelenskyy: We will respond to Russian strikes, military given orders evening address",
          "Zelenskyy we will respond Russian strikes military orders evening address quote"]


def ts(h):
    return (T0 + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")


def mkdb():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""CREATE TABLE alerts(id TEXT PRIMARY KEY, source TEXT, family TEXT, title TEXT, category TEXT, source_url TEXT,
      event_time TEXT, lat REAL, lon REAL, location TEXT, base INTEGER, official INTEGER, extra TEXT,
      first_seen TEXT, last_seen TEXT, cluster_id TEXT);
      CREATE TABLE clusters(cluster_id TEXT PRIMARY KEY, event_time TEXT, first_seen TEXT);""")
    return c


def put(c, i, title, event_h, seen_h=None):
    c.execute("INSERT INTO alerts(id,source,family,title,category,event_time,extra,first_seen,last_seen) VALUES(?,?,?,?,?,?,?,?,?)",
              (i, "s", "social", title, "conflict", ts(event_h) if event_h is not None else None, "{}", ts(seen_h if seen_h is not None else event_h), ts(seen_h if seen_h is not None else event_h)))
    return {"id": i}


class ClusterCap(unittest.TestCase):
    def setUp(self):
        # scan "now" must be after the data so the 48 h pool window includes it: pin now() to the data
        self._now = S.now
        self.clock = [T0]
        S.now = lambda: self.clock[0]

    def tearDown(self):
        S.now = self._now

    def run_posts(self, c, posts):
        """posts: (id, title, event_h, seen_h); one scan per post, like the live loop."""
        for i, title, eh, sh in posts:
            self.clock[0] = T0 + timedelta(hours=(sh if sh is not None else eh))
            S.assign_clusters(c, [put(c, i, title, eh, sh)])
        return {r["id"]: r["cluster_id"] for r in c.execute("SELECT id, cluster_id FROM alerts")}

    def spans(self, c, m):
        out = {}
        for cid in set(m.values()):
            ts_ = [S.item_t(dict(r)) for r in c.execute("SELECT * FROM alerts WHERE cluster_id=?", (cid,))]
            out[cid] = (max(ts_) - min(ts_))
        return out

    def test_a_88h_of_posts_split_into_clusters_of_24h_or_less(self):
        c = mkdb()
        posts = [("p%02d" % k, TITLES[k % 3], k * 8, None) for k in range(12)]   # 0..88 h, one every 8 h
        m = self.run_posts(c, posts)
        sp = self.spans(c, m)
        self.assertGreaterEqual(len(sp), 3, "88 h of posts at a 24 h cap needs at least 3 groups (was 1 chained group)")
        for cid, d in sp.items():
            self.assertLessEqual(d, timedelta(hours=24), "group %s spans %s" % (cid, d))

    def test_a_uncapped_matches_would_chain(self):
        # guard that the fixture really chains without the cap (the live bug): every adjacent pair matches
        ns = [dict(id=k, category="conflict", title=TITLES[k % 3], event_time=ts(k * 8), first_seen=ts(k * 8), extra="{}", lat=None, lon=None, family="social") for k in range(12)]
        self.assertTrue(all(S.matches(ns[k + 1], ns[k]) for k in range(11)))

    def test_b_missing_event_time_uses_first_seen_and_skips_old_cluster(self):
        old = dict(id="old", category="conflict", title=TITLES[0], event_time=ts(0), first_seen=ts(0), extra="{}", lat=None, lon=None, family="social")
        late = dict(id="late", category="conflict", title=TITLES[0], event_time=None, first_seen=ts(24 * 8), extra="{}", lat=None, lon=None, family="social")
        self.assertFalse(S.matches(late, old))
        self.assertFalse(S.matches(old, late))
        # and through assign_clusters
        c = mkdb()
        put(c, "old", TITLES[0], 0)
        c.execute("UPDATE alerts SET cluster_id='old' WHERE id='old'")
        c.execute("INSERT INTO clusters VALUES('old',?,?)", (ts(0), ts(0)))
        self.clock[0] = T0 + timedelta(hours=24 * 8)
        n = put(c, "late", TITLES[0], None, 24 * 8)
        S.assign_clusters(c, [n])
        self.assertEqual(c.execute("SELECT cluster_id FROM alerts WHERE id='late'").fetchone()[0], "late")

    def test_b_missing_event_time_within_window_still_joins(self):
        a = dict(id="a", category="conflict", title=TITLES[0], event_time=ts(0), first_seen=ts(0), extra="{}", lat=None, lon=None, family="social")
        b = dict(id="b", category="conflict", title=TITLES[1], event_time=None, first_seen=ts(3), extra="{}", lat=None, lon=None, family="social")
        self.assertTrue(S.matches(b, a))

    def test_c_posts_within_24h_cluster_together(self):
        c = mkdb()
        posts = [("q%d" % k, TITLES[k % 3], k * 3, None) for k in range(8)]   # 0..21 h, one every 3 h
        m = self.run_posts(c, posts)
        self.assertEqual(len(set(m.values())), 1, m)

    def test_c_unrelated_titles_do_not_cluster(self):
        c = mkdb()
        m = self.run_posts(c, [("u1", TITLES[0], 0, None), ("u2", "Flood warning issued for Pender County North Carolina river", 1, None)])
        self.assertEqual(len(set(m.values())), 2)

    def test_cap_uses_stored_group_start_when_members_aged_out_of_pool(self):
        # old group started 5 days ago (stored in clusters); its members are outside the 48 h pool; a fresh similar post must open a new group
        c = mkdb()
        c.execute("INSERT INTO clusters VALUES('mega',?,?)", (ts(0), ts(0)))
        put(c, "m1", TITLES[0], 100)          # a recent member still in the pool, group start is 100 h back
        c.execute("UPDATE alerts SET cluster_id='mega' WHERE id='m1'")
        self.clock[0] = T0 + timedelta(hours=104)
        S.assign_clusters(c, [put(c, "fresh", TITLES[1], 104)])
        self.assertEqual(c.execute("SELECT cluster_id FROM alerts WHERE id='fresh'").fetchone()[0], "fresh")

    def test_cluster_event_time_is_group_start_so_today_is_never_days_old(self):
        c = mkdb()
        posts = [("r%02d" % k, TITLES[k % 3], k * 8, None) for k in range(12)]
        m = self.run_posts(c, posts)
        for cid in set(m.values()):
            rows = [dict(r) for r in c.execute("SELECT * FROM alerts WHERE cluster_id=?", (cid,))]
            start, end = min(S.item_t(r) for r in rows), max(S.item_t(r) for r in rows)
            self.assertLessEqual(end - start, timedelta(hours=24))   # min(event_time) is therefore at most 24 h older than the newest member


if __name__ == "__main__":
    unittest.main()
