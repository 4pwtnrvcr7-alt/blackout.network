"""Dec 5 2026 (Matt pt647u + 'crime story was old' + 'only one story'): the newsletter's pictures are unique forever (persistent image ledger), every story is new by
the SOURCE's own date (no re-ingested old items, nothing an earlier brief carried), and every brief carries 3-5 new crime stories (local first) next to the
7-story total floor. Offline. Run: cd app && NEWSLETTER_NO_WORKER=1 python3 -m unittest tests.test_nl_unique_fresh_crime -v"""
import json, os, re, sqlite3, sys, tempfile, types, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.test_nl_dec3_min7 import N, V4, SCHEMA, AT, iso, TOPICS, SR   # shares the temp newsletter env of that module
import image_ledger as IL, nl_images as NI

SUB = {"id": None, "frequency": "twice", "interests": '["all"]', "loc_label": "Sanford, FL", "loc_kind": "city", "loc_cc": "US",
       "loc_lat": 28.80, "loc_lon": -81.27, "crime_brief": 1}


class _Ledger(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); IL._DB.clear()
        self.env = mock.patch.dict(os.environ, {"BN_IMAGE_LEDGER": os.path.join(self.tmp.name, "l.db")}); self.env.start()
        NI._HASH.clear(); self.seeded = mock.patch.object(NI, "SEEDED", set()); self.seeded.start()
        self.sd = mock.patch.dict(NI._SEEDED_DB, {"done": False}); self.sd.start()
    def tearDown(self):
        self.seeded.stop(); self.sd.stop()
        IL._DB.clear(); self.env.stop(); self.tmp.cleanup()
    def issue(self, slot="morning", day=6):
        return {"end": datetime(2026, 12, day, 12, 0, tzinfo=timezone.utc), "slot": slot}


class UniqueImages(_Ledger):
    POOL = [{"name": "nlhealf-d.jpg"}, {"name": "nlheale-d.jpg"}, {"name": "nlheald-d.jpg"}]
    def hashes(self, table):
        return mock.patch.object(NI, "_file_hashes", lambda name: table[name])
    def test_story_card_comes_first_and_catalog_is_not_touched(self):
        og = types.SimpleNamespace(url=lambda cid, title=None: f"https://blackout.network/og/card/{cid}.jpg?v=lite1-ab")
        with mock.patch.dict(sys.modules, {"og_lite": og}), self.hashes({"nlhealf-d.jpg": ("a", 1, 2)}):
            out = NI.choose(self.issue(), "divider:health", "https://blackout.network", self.POOL[:1], cid="0123456789abcdef", title="T")
        self.assertEqual(out["kind"], "story_card"); self.assertIn("/og/card/0123456789abcdef.jpg", out["src"])
    def test_a_story_card_another_story_already_has_is_refused(self):
        IL.add("/og/card/0123456789abcdef.jpg", "", "someone-else", None, None, "wire_lite")
        og = types.SimpleNamespace(url=lambda cid, title=None: f"https://blackout.network/og/card/{cid}.jpg?v=1")
        with mock.patch.dict(sys.modules, {"og_lite": og}), self.hashes({n["name"]: (n["name"], i * 1000 + 7, i * 1000 + 9) for i, n in enumerate(self.POOL)}):
            out = NI.choose(self.issue(), "divider:health", "https://blackout.network", self.POOL, cid="0123456789abcdef", title="T")
        self.assertEqual(out["kind"], "catalog")
    def test_ledger_held_and_near_duplicate_photos_are_skipped_and_exhaustion_is_no_image(self):
        far = lambda i: (0xFFFF0000FFFF0000 >> (i * 11)) ^ (i * 0x0F0F0F0F0F0F)
        table = {"nlhealf-d.jpg": ("s1", far(1), far(1)), "nlheale-d.jpg": ("s2", far(2), far(2)), "nlheald-d.jpg": ("s3", far(3), far(3))}
        with self.hashes(table), mock.patch.dict(sys.modules, {"og_lite": None}):
            IL.add("/bnt/media/nlhealf-d.jpg", "s1", "x7:old-story", *table["nlhealf-d.jpg"][1:], "x7")     # the lab-worker photo was used before
            IL.add("", "s3-different-bytes", "wire:other", table["nlheald-d.jpg"][1], table["nlheald-d.jpg"][2], "x7")   # a near-duplicate of the 3rd
            a = NI.choose(self.issue(), "divider:health", "https://blackout.network", self.POOL, start=0)
            self.assertEqual(a["name"], "nlheale-d.jpg")                                                    # skipped the used one and the near-duplicate
            IL.add("/bnt/media/nlheale-d.jpg", "s2", "wire:z", *table["nlheale-d.jpg"][1:], "x7")
            b = NI.choose(self.issue(day=7), "divider:health", "https://blackout.network", self.POOL, start=0)
            self.assertIsNone(b)                                                                            # nothing unused: no image, never a repeat
    def test_render_never_writes_commit_records_after_send_and_next_brief_never_repeats(self):
        table = {n["name"]: (n["name"], (i + 1) * 0x1111111111111111 & 0xFFFFFFFFFFFFFFFF, (i + 1) * 0x0707070707070707) for i, n in enumerate(self.POOL)}
        with self.hashes(table), mock.patch.dict(sys.modules, {"og_lite": None}):
            i1 = self.issue(); a = NI.choose(i1, "divider:health", "https://blackout.network", self.POOL)
            self.assertEqual(IL.count(), 0)                                                                 # rendering alone records nothing
            with NI.DryRun(): self.assertEqual(NI.commit(i1), 0); self.assertEqual(IL.count(), 0)          # a dry run never writes
            self.assertEqual(NI.commit(i1), 1); self.assertEqual(IL.count(), 1)
            again = NI.choose(self.issue(), "divider:health", "https://blackout.network", self.POOL)       # same brief, another subscriber: the same picture
            self.assertEqual(again["src"], a["src"])
            nxt = NI.choose(self.issue("evening"), "divider:health", "https://blackout.network", self.POOL)  # the next brief: a different one
            self.assertNotEqual(nxt["src"], a["src"])
    def test_pre_ledger_catalog_is_treated_as_used_and_seeded_once(self):
        self.seeded.stop(); self.addCleanup(self.seeded.start)
        full = NI._load_seeded(); self.assertIn("nlhealf-d.jpg", full); self.assertIn("planet-d.jpg", full)   # the lab-worker photo + the Earth still
        self.assertTrue(all(os.path.exists(os.path.join(os.path.dirname(NI.__file__), "theme_static", "media", n + ".b64")) for n in full))
        with mock.patch.object(NI, "SEEDED", full), mock.patch.dict(sys.modules, {"og_lite": None}):
            with NI.DryRun(): self.assertEqual(NI.ensure_seed(), 0); self.assertEqual(IL.count(), 0)   # a dry run never writes
            iss = self.issue()
            self.assertIsNone(NI.choose(iss, "divider:health", "https://blackout.network", [{"name": "nlhealf-d.jpg"}, {"name": "nlheala-d.jpg"}]))
            self.assertEqual(IL.count(), len(full))                                                      # the first real pick seeded the ledger once
            self.assertEqual(NI.ensure_seed(), 0)
            self.assertIsNotNone(IL.owner("https://blackout.network/bnt/media/nlhealf-d.jpg"))
    def test_two_slots_in_one_brief_never_share_a_picture(self):
        table = {n["name"]: (n["name"], (i + 1) * 0x1111111111111111 & 0xFFFFFFFFFFFFFFFF, (i + 1) * 0x0707070707070707) for i, n in enumerate(self.POOL)}
        with self.hashes(table), mock.patch.dict(sys.modules, {"og_lite": None}):
            iss = self.issue()
            a = NI.choose(iss, "divider:health", "https://blackout.network", self.POOL); b = NI.choose(iss, "divider:war", "https://blackout.network", self.POOL)
        self.assertNotEqual(a["src"], b["src"])
    def test_v4_pick_and_sections_use_the_unique_rule(self):
        C = {"base_url": "https://blackout.network"}
        with mock.patch.dict(sys.modules, {"og_lite": None}):
            iss = self.issue(); first = V4.pick("health", iss, C)
            self.assertTrue(first["src"].rsplit("/", 1)[1].startswith("nlheal"))
            # every health photo claimed elsewhere -> no divider image at all
            for im in V4.pool()["health"]:
                IL.add(f"/bnt/media/{im['name']}", "", f"wire:{im['name']}", None, None, "x7")
            self.assertIsNone(V4.pick("health", self.issue("evening"), C))
            # unmatched hazard: the Earth still, once; then none
            h1 = V4.pick("hazards", self.issue(), C, lead={"title": "Flood waters rise in Spain"}); self.assertTrue(h1["src"].endswith("planet-d.jpg"))
            NI.commit(self.issue()) if False else IL.add("/bnt/media/planet-d.jpg", "", "nl:2026-12-06@morning:divider:hazards", None, None, "newsletter_seed")
            self.assertIsNone(V4.pick("hazards", self.issue("evening"), C, lead={"title": "Flood waters rise in Spain"}))


def _row(c, cid, title, cat, loc, lat, lon, event_h, seen_h, rank=3, eff=2):
    ev, fs = iso(AT - timedelta(hours=event_h)), iso(AT - timedelta(hours=seen_h))
    c.execute("INSERT INTO clusters(cluster_id,title,category,location,lat,lon,event_time,first_seen,updated,score,confidence,n_items,n_families,families,links,watchlist,brief,high_at,rising,mentions_3h,eff_families,rank) "
              "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (cid, title, cat, loc, lat, lon, ev, fs, fs, 40, "", 3, eff, "[]", "[]", 0, "", fs, 0, 0, eff, rank))


class CrimeFloor(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(prefix="nlcrime_"); self.src = os.path.join(d, "src.db")
        self.p = mock.patch.dict(N.P, {"src": self.src, "db": os.path.join(d, "nl.db"), "log": os.path.join(d, "nl.log")}); self.p.start()
        self.pp = [mock.patch("newsletter_wx.for_sub", lambda sub, c=None: None), mock.patch("crime.brief_for", return_value=None)]
        for x in self.pp: x.start()
        self.c = sqlite3.connect(self.src); self.c.executescript(SCHEMA)
    def tearDown(self):
        self.c.close(); self.p.stop()
        for x in self.pp: x.stop()
    def crime(self, cid, title, loc, lat, lon, event_h=3, seen_h=2, rank=3):
        _row(self.c, cid, title, "crime", loc, lat, lon, event_h, seen_h, rank); self.c.commit()

    def seed(self):
        self.crime("c-sanford", "Sanford police arrest a man after an armed robbery at a downtown gas station", "Sanford, FL", 28.80, -81.27, 4, 3)
        self.crime("c-miami", "Miami detectives investigate a shooting that left two people wounded overnight", "Miami, FL", 25.77, -80.19, 5, 4, 4)
        self.crime("c-ohio", "Columbus police say a teenager was killed in a drive-by shooting on the east side", "Columbus, OH", None, None, 6, 5, 5)
        self.crime("c-texas", "Houston deputies search for suspects after a bank robbery turned into a car chase", "Houston, TX", None, None, 7, 6, 4)
        self.crime("c-paris", "Paris prosecutors open a murder inquiry after a stabbing near the Gare du Nord", "Paris, France", None, None, 8, 7, 6)

    def test_floor_is_three_to_five_local_first_then_region_then_country(self):
        self.seed()
        cr = N._subscriber_crime(SUB, at=AT, c=N.cfg())
        tiers = [x["tier"] for x in cr["items"]]
        self.assertGreaterEqual(len(cr["items"]), 3); self.assertLessEqual(len(cr["items"]), 5)
        self.assertEqual(tiers[0], "local"); self.assertEqual(tiers[1], "region"); self.assertEqual(tiers[2], "national")
        self.assertEqual(cr["items"][0]["cluster_id"], "c-sanford")
    def test_no_more_than_five_and_extra_world_stories_do_not_pad_past_the_floor(self):
        self.seed()
        for i in range(6): self.crime(f"c-x{i}", f"Chicago police investigate shooting number {i} on the south side overnight", "Chicago, IL", None, None, 3, 2, 3)
        cr = N._subscriber_crime(SUB, at=AT, c=N.cfg())
        self.assertEqual(len(cr["items"]), 3)    # local + region + national reached the floor; the rest of the wire does not pad it
    def test_a_re_ingested_old_item_is_not_new(self):
        # first_seen two hours ago, but the source dated it 5 days ago
        self.crime("c-old", "Sanford police announce an arrest in a robbery that happened last week", "Sanford, FL", 28.80, -81.27, event_h=120, seen_h=2)
        self.assertEqual(N._wire_crime_pool(AT, 24), []); self.assertEqual(N._wire_crime_pool(AT, 48), [])
        self.assertIsNone(N._subscriber_crime(SUB, at=AT, c=N.cfg()))
    def test_stories_an_earlier_brief_carried_are_never_repeated(self):
        self.seed()
        hist = {"c-sanford": {"sent_at": AT - timedelta(hours=12), "rank": 3, "kind": "new", "section": "crime"}}
        with mock.patch.object(N, "_history", lambda sid, at, c: (hist, [N.norm_title("Miami detectives investigate a shooting that left two people wounded overnight")])):
            cr = N._subscriber_crime(dict(SUB, id=9), at=AT, c=N.cfg())
        ids = [x["cluster_id"] for x in cr["items"]]
        self.assertNotIn("c-sanford", ids); self.assertNotIn("c-miami", ids); self.assertIn("c-ohio", ids)
    def test_widens_to_24h_only_when_short_and_never_past_it(self):
        self.crime("c-a", "Sanford deputies arrest two men after a burglary at a storage facility", "Sanford, FL", 28.80, -81.27, 14, 13)
        self.crime("c-b", "Orlando police investigate a deadly shooting outside a downtown nightclub", "Orlando, FL", 28.54, -81.38, 20, 19)
        self.crime("c-c", "Tampa detectives identify a suspect in a string of armed convenience store robberies", "Tampa, FL", None, None, 23, 22)
        self.crime("c-d", "Atlanta police say a man was stabbed outside a bar early Sunday", "Atlanta, GA", None, None, 30, 29)
        cr = N._subscriber_crime(SUB, at=AT, c=N.cfg())
        self.assertEqual({x["cluster_id"] for x in cr["items"]}, {"c-a", "c-b", "c-c"})
        for x in cr["items"]: self.assertLessEqual(N._crime_age_h(x, AT), 24)
    def test_the_brief_window_is_12h_and_older_stories_stay_out_when_the_floor_is_met(self):
        self.assertEqual(N.cfg()["crime_max_age_hours"], 12)
        self.crime("c-1", "Sanford police arrest a man after an armed robbery at a downtown gas station", "Sanford, FL", 28.80, -81.27, 2, 1)
        self.crime("c-2", "Orlando police investigate a deadly shooting outside a downtown nightclub", "Orlando, FL", 28.54, -81.38, 5, 4)
        self.crime("c-3", "Tampa detectives identify a suspect in a string of armed convenience store robberies", "Tampa, FL", None, None, 9, 8)
        self.crime("c-4", "Atlanta police say a man was stabbed outside a bar early Sunday morning", "Atlanta, GA", None, None, 13, 12)
        cr = N._subscriber_crime(SUB, at=AT, c=N.cfg())
        self.assertEqual({x["cluster_id"] for x in cr["items"]}, {"c-1", "c-2", "c-3"})
        for x in cr["items"]: self.assertLessEqual(N._crime_age_h(x, AT), 12)
    def test_a_story_card_the_same_brief_already_carries_is_not_repeated_in_the_crime_section(self):
        self.seed()
        issue = {"main": [{"cluster_id": "c-sanford", "title": "Sanford police arrest a man after an armed robbery at a downtown gas station"}],
                 "notable": [{"cluster_id": "x", "title": "Miami detectives investigate a shooting that left two people wounded overnight"}]}
        cr = N._subscriber_crime(SUB, at=AT, c=N.cfg(), issue=issue)
        ids = {x["cluster_id"] for x in cr["items"]}
        self.assertNotIn("c-sanford", ids); self.assertNotIn("c-miami", ids); self.assertGreaterEqual(len(ids), 3)
    def test_one_brief_reads_the_wire_once_per_window_not_once_per_tier(self):
        self.seed(); N._POOL_CACHE.clear()
        calls = []; real = N.src
        def counting(): calls.append(1); return real()
        with mock.patch.object(N, "src", counting):
            N._subscriber_crime(SUB, at=AT, c=N.cfg())
            n1 = len(calls); N._wire_crime_pool(AT, 12); N._wire_crime_pool(AT, 12)
        self.assertLessEqual(n1, 2); self.assertEqual(len(calls), n1)
    def test_global_block_for_a_reader_without_an_area_also_reaches_three(self):
        self.seed()
        cr = N._global_crime({"end": AT, "main": []}, dict(SUB, loc_label="", loc_lat=None, loc_lon=None, loc_cc=""), AT, N.cfg())
        self.assertGreaterEqual(len(cr["items"]), 3); self.assertLessEqual(len(cr["items"]), 5)
    def test_crime_stories_are_recorded_as_sent_and_then_excluded(self):
        self.seed()
        cr = N._subscriber_crime(dict(SUB, id=1), at=AT, c=N.cfg())
        k = N.db()
        try:
            k.execute("INSERT INTO subscribers(id,email,status,frequency,confirmed_at) VALUES(1,'a@b.c','confirmed','twice',?)", (iso(AT - timedelta(days=9)),))
            N.record_crime_sent(k, 77, 1, {"crime": cr}, AT); k.commit()
            hist, titles = N._history(1, AT + timedelta(hours=12), N.cfg())
        finally: k.close()
        for x in cr["items"]: self.assertIn(x["cluster_id"], hist)
        nxt = N._subscriber_crime(dict(SUB, id=1), at=AT + timedelta(hours=12), c=N.cfg())
        got = {x["cluster_id"] for x in (nxt or {}).get("items") or []}
        self.assertFalse(got & {x["cluster_id"] for x in cr["items"]})

    def test_v4_renders_the_crime_stories_local_first(self):
        self.seed()
        cr = N._subscriber_crime(SUB, at=AT, c=N.cfg())
        rows = V4._crime_items(cr, {"base_url": "https://blackout.network"}, N, at=AT)
        self.assertEqual([x["cluster_id"] for x in rows][:2], ["c-sanford", "c-miami"]); self.assertEqual(len(rows), len(cr["items"]))


class FreshStories(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(prefix="nlfresh_"); self.src = os.path.join(d, "src.db")
        self.p = mock.patch.dict(N.P, {"src": self.src, "db": os.path.join(d, "nl.db"), "log": os.path.join(d, "nl.log")}); self.p.start()
        self.pp = [mock.patch("newsletter_wx.for_sub", lambda sub, c=None: None), mock.patch.dict(os.environ, {"NEWSLETTER_ANALYSIS_JSON": os.path.join(d, "none.json")})]
        for x in self.pp: x.start()
        self.c = sqlite3.connect(self.src); self.c.executescript(SCHEMA)
    def tearDown(self):
        self.c.close(); self.p.stop()
        for x in self.pp: x.stop()
    def test_re_ingested_old_stories_never_enter_the_brief_even_to_reach_seven(self):
        for i, t in enumerate(TOPICS): _row(self.c, f"n{i:03d}", t, "war/conflict", "Somewhere", None, None, 5 + i * 0.3, 4)       # 12 new stories
        for i in range(5): _row(self.c, f"o{i:03d}", f"Old story number {i} about the conflict resurfaces in a new feed", "war/conflict", "Somewhere", None, None, 24 * (3 + i), 2, rank=6)
        self.c.commit()
        with mock.patch.object(SR, "reports", lambda: {"notes": {}, "alias": {}, "newsletter_hold": []}):
            iss = N.build_issue({"id": None, "frequency": "twice", "interests": '["all"]'}, at=AT, slot="evening", c=N.cfg())
        ids = [it["cluster_id"] for sec in ("main", "notable", "politics", "updates", "developing", "near") for it in iss.get(sec) or []]
        self.assertFalse([i for i in ids if i.startswith("o")], ids)
        self.assertGreaterEqual(N.brief_story_count(iss), 7)
        for sec in ("main", "notable", "politics", "developing"):
            for it in iss.get(sec) or []: self.assertLessEqual((AT - N._event_time(it)).total_seconds() / 3600, 24)
    def test_default_new_cap_is_24h(self):
        self.assertEqual(N.cfg()["new_max_age_hours"], 24); self.assertEqual(N.cfg()["crime_min_items"], 3); self.assertEqual(N.cfg()["crime_max_items"], 5)



class HubMerge(unittest.TestCase):
    """The brief must see the same live wire the public /wire does: blackout.db UNION wire_hub.db (h- ids)."""
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="nlhub_"); self.src = os.path.join(self.d, "blackout.db"); self.hub = os.path.join(self.d, "wire_hub.db")
        self.p = mock.patch.dict(N.P, {"src": self.src, "db": os.path.join(self.d, "nl.db"), "log": os.path.join(self.d, "nl.log")}); self.p.start()
        self.env = mock.patch.dict(os.environ, {"BN_WIRE_HUB_DB": self.hub, "BN_WIRE_HUB_MERGE": "1"}); self.env.start()
        def _mk(path, cid, title, ev=None, watchlist=0):
            ev = ev or iso(AT - timedelta(hours=3))
            c = sqlite3.connect(path)
            if not c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='clusters'").fetchone():
                c.executescript(SCHEMA)
            c.execute("INSERT INTO clusters(cluster_id,title,category,location,lat,lon,event_time,first_seen,updated,score,confidence,n_items,n_families,families,links,watchlist,brief,high_at,rising,mentions_3h,eff_families,rank) "
                      "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (cid, title, "crime", "Houston, TX", None, None, ev, ev, ev, 40, "", 3, 2, "[]", "[]", int(watchlist), "", ev, 0, 0, 2, 4))
            c.commit(); c.close()
        self._mk = _mk
    def tearDown(self):
        self.p.stop(); self.env.stop()
    def test_src_sees_hub_crime_rows_the_wire_has(self):
        self._mk(self.src, "classic000000001", "Houston deputies search for suspects after a bank robbery turned into a car chase")
        self._mk(self.hub, "h-abc123def456", "Cincinnati police investigate a Millvale shooting on Bowling Green Court", watchlist=1)
        ids = {r["cluster_id"] for r in N.src().execute("SELECT cluster_id FROM clusters").fetchall()}
        self.assertEqual(ids, {"classic000000001", "h-abc123def456"})
        pool = N._wire_crime_pool(AT, 24)
        self.assertEqual({x["cluster_id"] for x in pool}, {"classic000000001", "h-abc123def456"})
    def test_no_hub_file_is_classic_only(self):
        self._mk(self.src, "classic000000001", "Houston deputies search for suspects after a bank robbery turned into a car chase")
        os.remove(self.hub) if os.path.exists(self.hub) else None
        ids = {r["cluster_id"] for r in N.src().execute("SELECT cluster_id FROM clusters").fetchall()}
        self.assertEqual(ids, {"classic000000001"})
    def test_classic_watchlist_is_not_treated_as_hub(self):
        self._mk(self.src, "classic-wl-1", "A single-source unconfirmed report about a robbery downtown", watchlist=1)
        self._mk(self.hub, "h-live001", "Cincinnati police investigate a Millvale shooting on Bowling Green Court", watchlist=1)
        pool = {x["cluster_id"] for x in N._wire_crime_pool(AT, 24)}
        self.assertEqual(pool, {"h-live001"})
    def test_crime_floor_fills_from_the_hub(self):
        self._mk(self.src, "c-sanford", "Sanford police arrest a man after an armed robbery at a downtown gas station")
        # put the src row in Florida so it is local; hub rows are national
        c=sqlite3.connect(self.src); c.execute("UPDATE clusters SET location=?, lat=?, lon=? WHERE cluster_id=?", ("Sanford, FL", 28.80, -81.27, "c-sanford")); c.commit(); c.close()
        self._mk(self.hub, "h-mia001", "Miami detectives investigate a shooting that left two people wounded overnight", watchlist=1)
        self._mk(self.hub, "h-oh001", "Columbus police say a teenager was killed in a drive-by shooting on the east side", watchlist=1)
        self._mk(self.hub, "h-tx001", "Houston deputies search for suspects after a bank robbery turned into a car chase", watchlist=1)
        with mock.patch("newsletter_wx.for_sub", lambda sub, c=None: None), mock.patch("crime.brief_for", return_value=None):
            cr = N._subscriber_crime(SUB, at=AT, c=N.cfg())
        self.assertGreaterEqual(len(cr["items"]), 3)
        self.assertTrue(any(x["cluster_id"].startswith("h-") for x in cr["items"]))



class CrimeFloorGate(unittest.TestCase):
    def test_qa_blocks_a_brief_short_of_the_crime_floor(self):
        iss = {"slot": "morning", "main": [{"cluster_id": f"n{i}", "title": f"Story {i} about a real event somewhere"} for i in range(7)],
               "notable": [], "politics": [], "quiet": False, "_crime_required": True, "crime": {"items": [{"title": "one"}]}}
        blockers = N.brief_floor_blockers(iss, N.cfg())
        self.assertTrue(any("crime section" in b for b in blockers))
        iss["crime"] = {"items": [{"title": "a"}, {"title": "b"}, {"title": "c"}]}
        self.assertFalse(any("crime section" in b for b in N.brief_floor_blockers(iss, N.cfg())))
        iss.pop("_crime_required")
        iss["crime"] = {"items": []}
        self.assertFalse(any("crime section" in b for b in N.brief_floor_blockers(iss, N.cfg())))  # readers who did not opt in are unchanged

class CrimeTitleAndExpiredAlerts(unittest.TestCase):
    def test_a_crime_story_must_read_as_a_crime(self):
        ok = ["12-year-old DeLand boy dies after accidental shooting at Deltona home, deputies say", "Death investigation underway in Wesley Chapel",
              "Sanford police arrest a man after an armed robbery at a downtown gas station", "Suspect charged after house fire was set on purpose, deputies say",
              "Two men arrested after a deadly crash was linked to a DUI"]
        bad = ["Multiple cats killed in Spring Hill house fire", "Crash on I-4 closes two lanes near Lake Mary", "Storm damage reported across Seminole County",
               "Garden gnome festival returns to Orlando this weekend"]
        for t in ok: self.assertTrue(N._crime_title_ok(t), t)
        for t in bad: self.assertFalse(N._crime_title_ok(t), t)
    def test_wire_pool_drops_a_crime_tagged_house_fire(self):
        d = tempfile.mkdtemp(prefix="nlcrime2_"); src = os.path.join(d, "src.db")
        with mock.patch.dict(N.P, {"src": src, "db": os.path.join(d, "nl.db"), "log": os.path.join(d, "nl.log")}):
            c = sqlite3.connect(src); c.executescript(SCHEMA)
            from tests.test_nl_unique_fresh_crime import _row
            _row(c, "c-cats", "Multiple cats killed in Spring Hill house fire", "crime", "Spring Hill, FL", 28.4, -82.5, 3, 2, 3)
            _row(c, "c-ok", "Hernando deputies arrest a man after an armed robbery at a Spring Hill store", "crime", "Spring Hill, FL", 28.4, -82.5, 3, 2, 3)
            c.commit(); c.close(); N._POOL_CACHE.clear()
            ids = {x["cluster_id"] for x in N._wire_crime_pool(AT, 12)}
        self.assertEqual(ids, {"c-ok"})
    def test_expired_nws_warning_is_detected_and_a_live_one_is_not(self):
        t = "Tornado Warning issued December 5 at 3:08PM CST until December 5 at 4:15PM CST by NWS Shreveport LA"
        self.assertTrue(N._alert_expired(t, datetime(2026, 12, 6, 2, 41, tzinfo=timezone.utc)))     # 4:15 PM CST = 22:15 UTC, ended hours ago
        self.assertFalse(N._alert_expired(t, datetime(2026, 12, 5, 21, 30, tzinfo=timezone.utc)))   # 3:30 PM CST: still in force
        self.assertFalse(N._alert_expired("Fort Hood shooter executed in same place he killed 13 people", AT))
        self.assertTrue(N._alert_expired("Winter Weather Advisory in effect until 6:00 AM EST by NWS Buffalo", datetime(2026, 12, 6, 14, 0, tzinfo=timezone.utc)))
    def test_recency_floor_drops_an_expired_warning_card(self):
        issue = {"end": datetime(2026, 12, 6, 2, 41, tzinfo=timezone.utc), "main": [
            {"cluster_id": "w1", "title": "Tornado Warning issued December 5 at 3:08PM CST until December 5 at 4:15PM CST by NWS Shreveport LA", "when": datetime(2026, 12, 5, 21, 10, tzinfo=timezone.utc)},
            {"cluster_id": "n1", "title": "More than 30 killed in attacks in central Nigeria", "when": datetime(2026, 12, 5, 11, 34, tzinfo=timezone.utc)}]}
        dropped = N.apply_recency_floor(issue, N.cfg())
        self.assertEqual([d[1] for d in dropped], ["w1"]); self.assertEqual([x["cluster_id"] for x in issue["main"]], ["n1"])

class ProbeLedgerCheck(_Ledger):
    def test_reports_a_picture_the_ledger_already_holds_and_never_writes(self):
        IL.add("https://blackout.network/bnt/media/a.jpg", "sha-a", "x7:1", 1234, 5678, "x7")
        n0 = IL.count()
        out = N.probe_ledger_check([{"url": "https://blackout.network/bnt/media/a.jpg", "sha": "sha-a", "dh": 1234, "ph": 5678},
                                    {"url": "https://blackout.network/bnt/media/b.jpg", "sha": "sha-b", "dh": 0x7FFFFFFF00000000, "ph": 0x5555555555555555}])
        self.assertIsNotNone(out["results"][0]["dup"]); self.assertIsNone(out["results"][1]["dup"])
        self.assertEqual(IL.count(), n0)


class ProbeAsyncAndSpeed(unittest.TestCase):
    def test_async_probe_runs_in_the_background_and_reports_errors_without_raising(self):
        import time
        with mock.patch.object(N, "probe_subscriber", lambda em, slot=None: {"found": True, "slot": slot, "em": em}):
            j = N.probe_async_start("a@b.c", "morning")["job"]
            for _ in range(50):
                r = N.probe_async_get(j)
                if r["state"] != "running": break
                time.sleep(0.02)
        self.assertEqual(r["state"], "done"); self.assertEqual(r["probe"]["slot"], "morning"); self.assertIn("elapsed_s", r)
        with mock.patch.object(N, "probe_subscriber", side_effect=RuntimeError("boom")):
            j = N.probe_async_start("a@b.c", "morning")["job"]
            for _ in range(50):
                r = N.probe_async_get(j)
                if r["state"] != "running": break
                time.sleep(0.02)
        self.assertEqual(r["state"], "error"); self.assertIn("boom", r["error"])
        self.assertEqual(N.probe_async_get("nope")["state"], "unknown")
    def test_dedupe_gazetteer_is_memoized_per_title(self):
        N._DEDUPE_GAZ_MEMO.clear(); calls = []
        def fake(t, b): calls.append(t); return {"place": "Sanford, FL", "precision": "city"}
        with mock.patch.object(N, "_place_from_headline", fake):
            a = N._dedupe_gazetteer("Sanford police arrest a man"); b = N._dedupe_gazetteer("Sanford police arrest a man")
        self.assertEqual(a, b); self.assertEqual(a, ["Sanford, FL"]); self.assertEqual(len(calls), 1)

if __name__ == "__main__":
    unittest.main()
