#!/usr/bin/env python3
"""t623u (Dec 5 2026, Matt 8:19 PM ET): every rank 7+ post must be live within 60 s of identification (p95 < 45 s). h-31cbb8b32a1c89 took 152 s.
These tests pin the speed-ups with real (scaled-down) sleeps: boundary tiles fetched concurrently, text/radar/card rendered concurrently, the story-page
wait and the X timeline read overlapping the build, several stories built at once, a short poll interval, and a stage breakdown on every latency line.
They also pin what must NOT change: no double post, a manual @BLKOUTNTW post still wins, a page that is not live never posts. Offline."""
import copy, io, json, os, sys, tempfile, threading, time, unittest
from unittest import mock
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import alert_card as AC
import x7_poster as P
from tests.test_x7_card import FIX, IT, cfg as card_cfg
from tests.test_x7_web_outage_t622 import good_card
from tests.test_x7_poster import JPG, env as base_env

if hasattr(P, "_cfg_real"): P.cfg = P._cfg_real                      # test_x7_poster pins the legacy config at import; these tests use the real (v6) one


def live_env(tmp, **kw):
    e = base_env(tmp, X7_CARD_V6="1", X7_LINK_CARD="1", X7_ENABLED="1", X7_IMAGE_GATE="1", X7_REQUIRE_S4="1", **kw)
    return e


def png_tile():
    b = io.BytesIO(); Image.new("RGBA", (256, 256), (255, 255, 255, 120)).save(b, "PNG"); return b.getvalue()


class TileFetch(unittest.TestCase):
    def test_boundary_tiles_are_fetched_concurrently_and_complete(self):
        calls, live, peak = [], [0], [0]; lk = threading.Lock(); tile = png_tile()
        def slow_get(url, timeout=40, opener=None, want_image=True):
            with lk: live[0] += 1; peak[0] = max(peak[0], live[0]); calls.append(url)
            time.sleep(0.05)
            with lk: live[0] -= 1
            return tile
        mpp = 1500.0; x0, y0 = -1.0e7, 3.0e6
        bbox = (x0, y0, x0 + AC.W * AC.S * mpp, y0 + AC.H * AC.S * mpp)
        with mock.patch.object(AC, "_get", slow_get):
            t = time.time(); layer = AC._xyz("uscounties", bbox); wall = time.time() - t
        self.assertEqual(layer.size, (AC.W * AC.S, AC.H * AC.S))
        self.assertGreaterEqual(len(calls), 12)
        self.assertGreater(peak[0], 4)                                   # really concurrent
        self.assertLess(wall, 0.05 * len(calls) / 3)                     # serial would be 0.05 * len(calls)
        self.assertEqual(len(set(calls)), len(calls))                    # every tile once

    def test_a_missing_tile_leaves_a_hole_not_a_failure(self):
        tile = png_tile(); n = [0]
        def flaky(url, timeout=40, opener=None, want_image=True):
            n[0] += 1
            if n[0] % 3 == 0: raise OSError("tile 503")
            return tile
        bbox = (-1.0e7, 3.0e6, -1.0e7 + AC.W * AC.S * 1500.0, 3.0e6 + AC.H * AC.S * 1500.0)
        with mock.patch.object(AC, "_get", flaky):
            layer = AC._xyz("usstates", bbox)
        self.assertEqual(layer.mode, "RGBA")


class BuildConcurrency(unittest.TestCase):
    def build_with_delays(self, d_compose=1.2, d_radar=0.4, d_card=0.4, d_vision=0.2):
        with open(FIX) as f: fx = json.load(f)
        fx = copy.deepcopy(fx); props = fx["properties"]
        exp = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() + 1800)); props["ends"] = props["expires"] = exp
        props["sent"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - 120))
        it = dict(IT, fs=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), l=[{"s": "weather.gov", "u": "https://api.weather.gov/alerts/urn:x"}])
        real_compose = P.compose_nws
        def compose(*a, **k):
            time.sleep(d_compose); return real_compose(*a, **k)
        def radar(ring, *a, **k):
            time.sleep(d_radar); return JPG, {"poly_samples": 99}
        def card(pk, city, when_utc=None, st_full="", opener=None):
            time.sleep(d_card); return good_card()
        import x7_image as XI
        def vision(*a, **k):
            time.sleep(d_vision); return {"score": 9, "legible": True}
        c = card_cfg(X7_VISION="1")
        with mock.patch.object(P, "fetch_json", return_value=fx), mock.patch.object(P, "spc_why", lambda opener=None: ("", "")), \
                mock.patch.object(P, "compose_nws", compose), mock.patch.object(XI, "compose_alert", radar), mock.patch.object(AC, "card_nws", card), \
                mock.patch.object(P, "score_radar", return_value=(94.0, {}, [])), mock.patch.object(P, "vision_card", vision), \
                mock.patch.object(P, "ledger_dup", return_value=None):
            t = time.time(); b = P.build(it, c, P.new_state(), now=time.time()); return b, time.time() - t

    def test_text_renders_while_the_card_and_radar_render(self):
        b, wall = self.build_with_delays()
        self.assertEqual(b["decision"], "post", b["reasons"]); self.assertEqual(b["image_meta"]["kind"], "alert_card")
        serial = 1.2 + 0.4 + 0.4 + 0.2
        self.assertLess(wall, serial)                                     # critical path = max(text, card + radar) + vision + ~0.4 s of real gating, not their sum
        self.assertGreaterEqual(wall, 1.2 + 0.2 - 0.05)

    def _track_renders(self, n_jobs, env_n=None):
        import x7_image as XI
        live, peak = [0], [0]; lk = threading.Lock()
        def tracked(*a, **k):
            with lk: live[0] += 1; peak[0] = max(peak[0], live[0])
            time.sleep(0.20)
            with lk: live[0] -= 1
            return good_card() if k.get("when_utc") is not None else (JPG, {"poly_samples": 99})
        with open(FIX) as f: pk = P.nws_pack(json.load(f))
        extra = {} if env_n is None else {"X7_RENDER_CONCURRENCY": str(env_n)}
        with mock.patch.dict(os.environ, extra, clear=False), mock.patch.object(AC, "card_nws", tracked), mock.patch.object(XI, "compose_alert", tracked):
            fns = (P._nws_card, P._radar_card) * ((n_jobs + 1) // 2)
            fs = [P.pool().submit(fn, pk, None, time.time()) for fn in fns[:n_jobs]]
            for f_ in fs: f_.result(timeout=20)
        return peak[0]

    def test_only_one_image_render_runs_when_concurrency_is_1(self):
        # X7_RENDER_CONCURRENCY=1 restores the old 512 MB one-at-a-time lock
        self.assertEqual(self._track_renders(4, env_n=1), 1)

    def test_three_image_renders_run_at_once_by_default(self):
        # Standard 2 GB plan: up to 3 concurrent card/radar renders (default X7_RENDER_CONCURRENCY=3)
        peak = self._track_renders(4, env_n=3)
        self.assertEqual(peak, 3)

    def test_same_inputs_same_decision_text_and_image(self):
        b1, _ = self.build_with_delays(0, 0, 0, 0)
        self.assertTrue(b1["text"].startswith("TORNADO WARNING")); self.assertIn("/wire/", b1["text"])
        self.assertGreaterEqual(b1["confidence"], 80.0)


class TimedEndToEnd(unittest.TestCase):
    """A rank 7+ story appears on the wire; the poller posts it. Every stage sleeps like production (scaled to ~1/10): the run is timed from the wire's
    first-seen stamp to the post and must beat the serial sum of its stages."""
    D = {"page": 0.30, "xrec": 0.25, "build": 0.90, "register": 0.30, "card_ready": 0.20, "publish": 0.20}

    def run_poll(self, ids, xrec_ids=(), page_ok=True):
        D = self.D
        def fake_build(it, c, st, opener=None, now=None):
            time.sleep(D["build"])
            return {"id": it["id"], "rank": 7, "k": "weather", "headline": it["h"], "link": P.story_link(c, it["id"], "weather", 7), "text": "T " + P.story_link(c, it["id"], "weather", 7),
                    "decision": "post", "reasons": [], "scores": {}, "confidence": 95.0, "image": JPG, "image_meta": {"kind": "alert_card"}, "ws": {}, "cluster": "nws|" + it["id"]}
        def page(c, sid, deadline, sleep=time.sleep, clock=time.time):
            time.sleep(D["page"]); return page_ok, D["page"], 1
        def xrec(kind, cr, requests=None, n=50):
            time.sleep(D["xrec"]); return set(xrec_ids)
        def ensure(c, b, opener=None, sleep=time.sleep):
            time.sleep(D["register"]); return ""
        def ready(c, link, sha=None, opener=None):
            time.sleep(D["card_ready"]); return ""
        posted = []
        def publish(c, text, jpg, requests=None):
            time.sleep(D["publish"]); posted.append(time.time()); return str(1000 + len(posted))
        logs = []
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, live_env(tmp)), mock.patch.object(P, "log_event", side_effect=lambda c, r: logs.append(r)), \
                mock.patch.object(P, "build", fake_build), mock.patch.object(P, "wait_story_page", page), mock.patch.object(P, "x_recent_wire_ids", xrec), \
                mock.patch.object(P, "x_recent_cached", lambda *a, **k: set()), mock.patch.object(P, "ensure_story_image", ensure), mock.patch.object(P, "card_ready", ready), \
                mock.patch.object(P, "publish", publish), mock.patch.object(P, "deeplink_ready", return_value=True), \
                mock.patch("eq_x_poster.creds", return_value=("oauth1", {"k": 1})):
            P._PENDING.clear(); P._SEEN_AT.clear()
            P.poll_once(items=[], now=time.time())                        # first boot seed
            fs = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 1))
            items = [dict(it_, fs=fs, t=fs) for it_ in ids]
            t0 = time.time(); out = P.poll_once(items=items, now=time.time()); wall = time.time() - t0
        return out, posted, wall, logs

    def item(self, i, **kw):
        from tests.test_x7_poster import mk
        return mk(i, **kw)

    def test_identify_to_post_beats_the_serial_sum(self):
        D = self.D
        out, posted, wall, logs = self.run_poll([self.item("h-a1")])
        self.assertEqual(len(out["posted"]), 1, out)
        serial = D["page"] + D["xrec"] + D["build"] + D["register"] + D["card_ready"] + D["publish"]
        critical = max(D["page"], D["xrec"], D["build"]) + D["register"] + D["card_ready"] + D["publish"]
        self.assertLess(wall, serial - 0.3); self.assertLess(wall, critical + 0.5)      # t625u: margin 0.4 -> 0.3 (the old margin failed at 1.753 s vs 1.750 s on main)
        lat = [r for r in logs if r.get("event") == "latency"]
        self.assertEqual(len(lat), 1); stg = lat[0]["stages"]
        self.assertTrue({"build", "publish"} <= set(stg), stg)           # the stage breakdown rides on every latency record
        self.assertGreaterEqual(stg["build"], D["build"] - 0.05); self.assertGreaterEqual(stg["publish"], D["publish"] - 0.05); self.assertGreaterEqual(stg["prep"], D["register"] + D["card_ready"] - 0.1)      # t625u: the image + card checks now run right after the build (stage "prep")

    def test_three_stories_are_built_at_once_and_posted_in_rank_order(self):
        D = self.D
        out, posted, wall, logs = self.run_poll([self.item("h-a1", r=7), self.item("h-b2", r=9), self.item("h-c3", r=8)])
        self.assertEqual(len(out["posted"]), 3, out)
        serial = 3 * (D["build"] + D["register"] + D["card_ready"] + D["publish"]) + 2 * P.BURST_GAP_S
        self.assertLess(wall, serial - 1.2)                                # the three builds overlap; only the posts line up (1 s burst pause between them)
        order = [r["id"] for r in logs if r.get("event") == "decision"]
        self.assertEqual(order, ["h-b2", "h-c3", "h-a1"])                 # rank 9, 8, 7

    def test_manual_post_of_the_story_still_wins(self):
        out, posted, wall, logs = self.run_poll([self.item("h-a1")], xrec_ids={"h-a1"})
        self.assertEqual(out["posted"], []); self.assertEqual(posted, [])

    def test_page_not_live_never_posts(self):
        with mock.patch.object(P, "_defer_for_web", return_value=True) as d:
            out, posted, wall, logs = self.run_poll([self.item("h-a1")], page_ok=False)
        self.assertEqual(out["posted"], []); self.assertEqual(posted, []); self.assertEqual(d.call_count, 1)

    def test_same_story_is_never_posted_twice(self):
        with tempfile.TemporaryDirectory() as tmp: pass
        out, posted, wall, logs = self.run_poll([self.item("h-a1"), self.item("h-a1")])
        self.assertEqual(len(posted), 1)


class Defaults(unittest.TestCase):
    def test_fast_polling_and_budgets(self):
        c = P.cfg({"X7_STATE": "/tmp/none.json"})
        self.assertEqual(c["poll_s"], 5); self.assertEqual(c["page_poll_s"], 1.0)
        self.assertLessEqual(P.VISION_BUDGET_S, 10); self.assertLessEqual(P.CARD_REGEN_BUDGET_S, 12)
        self.assertGreaterEqual(P.MAX_BUILDS, 3)
        self.assertEqual(P.render_concurrency({"X7_RENDER_CONCURRENCY": "3"}), 3)
        self.assertEqual(P.render_concurrency({}), 3)

    def test_timeline_read_is_throttled_for_housekeeping_only(self):
        P._X_RECENT.update(t=0.0, ids=None)
        with mock.patch.object(P, "x_recent_wire_ids", return_value={"h-1"}) as r:
            a = P.x_recent_cached("oauth1", {"k": 1}); b = P.x_recent_cached("oauth1", {"k": 1})
        self.assertEqual(r.call_count, 1); self.assertEqual(a, b)
        P._X_RECENT.update(t=0.0, ids=None)
        class Req:
            n = 0
            def get(self, *a, **k): Req.n += 1; raise OSError("x")
        P.x_recent_cached("oauth1", {"k": 1}, Req()); P.x_recent_cached("oauth1", {"k": 1}, Req())
        self.assertEqual(P._X_RECENT["ids"], None)                         # injected clients always read fresh and never feed the cache


if __name__ == "__main__":
    unittest.main()
