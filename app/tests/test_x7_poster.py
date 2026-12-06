"""x7_poster: rank 7+ X poster in the approved sample format (t459u-t462u, Dec 4 2026). Offline: no network, no X, no database writes."""
import json, os, sys, tempfile, time, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import x7_poster as P

# t570u: these suites pin the pre-v6 behaviour (media upload + Heat Map link). The v6 card + link-card path is tested in test_x7_card.py.
if not hasattr(P, "_cfg_real"):
    P._cfg_real = P.cfg
    def _legacy_cfg(env=None, _r=P._cfg_real):
        e = dict(os.environ if env is None else env); e.setdefault("X7_CARD_V6", "0"); e.setdefault("X7_LINK_CARD", "0")
        return _r(e)
    P.cfg = _legacy_cfg
import x7_node as N

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "x7_alert_tor_harris.json")
SID = "h-3cf7d66f2cf11e"
ITEM = {"id": SID, "t": "2026-12-03T23:17:24Z", "fs": "2026-12-03T23:17:24Z", "h": "Tornado Warning for Harris, TX, USA until 5:45PM CST",
        "s": "National Weather Service Houston/Galveston, TX", "d": "Issued Dec 3 at 5:15PM CST by the National Weather Service in Houston/Galveston, TX. "
        "In effect until Dec 3 at 5:45PM CST.", "k": "weather", "r": 7, "loc": "Harris, TX, USA", "src": ["weather.gov"], "a": 0, "lat": 30.032, "lon": -95.584,
        "l": [{"s": "weather.gov", "u": "https://api.weather.gov/alerts/urn:oid:2.49.0.1.840.0.x.001.1"}],
        "tg": ["#Harris", "#Texas", "#USA", "#SevereWeather", "#Tornado", "#NWS", "#WeatherAlert"]}
JPG = b"\xff\xd8\xff" + b"0" * 6000
NOW = 1796339940.0      # 2026-12-03 23:19 UTC


def mk(i, **kw):
    return dict(ITEM, id=i, l=[{"s": "weather.gov", "u": "https://api.weather.gov/alerts/urn:" + i}], **kw)


def env(tmp, **kw):
    e = {"X7_STATE": os.path.join(tmp, "x7_state.json"), "X7_VISION": "0", "X7_NODE": "http://127.0.0.1:9", "X7_REQUIRE_S4": "0",
         "X7_REQUIRE_DEEPLINK": "0", "BN_WORKER_SECRET": "s" * 40, "X7_IMAGE_GATE": "0"}
    e.update(kw); return e


class SampleFormat(unittest.TestCase):
    def setUp(self):
        with open(FIX) as f: self.pk = P.nws_pack(json.load(f))
        self.c = P.cfg({"X7_STATE": "/tmp/none.json"})

    def test_fact_pack_is_quote_only(self):
        pk = self.pk
        self.assertEqual(pk["event"], "Tornado Warning")
        self.assertEqual((pk["t0"], pk["t1"], pk["tz"]), ("5:15PM", "5:45PM", "CST"))
        self.assertEqual((pk["dir"], pk["speed"]), ("NE", "35"))
        self.assertEqual(pk["hail"].lower(), "quarter size hail")
        self.assertEqual(pk["locations"], ["Tomball", "Hooks Airport"])
        self.assertEqual(pk["states"], ["TX"]); self.assertEqual(pk["counties"], ["Harris"])
        self.assertFalse(pk["observed"])                       # radar indicated, never "confirmed"
        self.assertTrue(pk["ring"] and len(pk["ring"]) >= 4)

    def test_post_matches_the_approved_sample(self):
        with mock.patch.object(P, "spc_why", lambda opener=None: ("", "")), mock.patch.dict(os.environ, {"XAI_API_KEY": ""}):
            text, ws, tags, city, _ = P.compose_nws(ITEM, self.pk, self.c, P.new_state(), P.map_link(self.c, SID))
        lines = text.split("\n\n")
        self.assertEqual(lines[0], "TORNADO WARNING: Tomball, Harris County, TX, 5:15 to 5:45 PM CST.")     # hook: WHAT + WHERE + WHEN
        self.assertIn("rotating storm", lines[1]); self.assertIn("NE at 35 mph", lines[1]); self.assertIn("quarter-size hail", lines[1])
        self.assertEqual(lines[2], f"Take cover. Live map: https://blackout.network/map?story={SID}&s=x")
        self.assertEqual(lines[3], "#Tomball #Texas #USA #Tornado #SevereWeather")
        self.assertLessEqual(P.x_len(text), 280)
        ok, why = P.text_ok(text, self.c, SID, self.pk["desc"] + " " + self.pk["headline"])
        self.assertTrue(ok, why)
        for k in ("who", "what", "when", "where", "why"): self.assertTrue(ws[k], k)
        self.assertEqual(city["name"], "Tomball")

    def test_why_clause_from_the_outlook_only_when_it_covers_the_state(self):
        spc = "Severe thunderstorms capable of tornadoes will be possible today from parts of east Texas into far northwest Louisiana as a warm front lifts north."
        st = P.new_state()
        with mock.patch.dict(os.environ, {"XAI_API_KEY": "k"}):
            with mock.patch.object(P, "call_xai", return_value=('{"why": "as a warm front lifts"}', 0.001)):
                self.assertEqual(P.ai_why(spc, self.c, st, "TX"), "as a warm front lifts")
                self.assertEqual(P.ai_why(spc, self.c, st, "MN"), "")                # outlook does not cover Minnesota
            with mock.patch.object(P, "call_xai", return_value=('{"why": "as a strong dryline sharpens"}', 0.001)):
                self.assertEqual(P.ai_why(spc, self.c, st, "TX"), "")                # 'dryline' is not in the outlook
            with mock.patch.object(P, "call_xai", return_value=('{"why": "as 70 degree dewpoints surge"}', 0.001)):
                self.assertEqual(P.ai_why(spc, self.c, st, "TX"), "")                # no numbers
            with mock.patch.object(P, "call_xai", return_value=('{"why": "as a warm front lifts across east Texas"}', 0.001)):
                self.assertEqual(P.ai_why(spc, self.c, st, "TX"), "")                # cause only: a place could point at the wrong part of the state


class Expiry(unittest.TestCase):
    def test_expired_warning_is_skipped(self):
        with open(FIX) as f: alert = json.load(f)
        c = P.cfg({"X7_STATE": "/tmp/none.json"})
        with mock.patch.object(P, "fetch_json", return_value=alert):
            b = P.build(ITEM, c, P.new_state(), None, NOW + 3600)       # 00:19 UTC, the warning ended 23:45 UTC
        self.assertEqual((b["decision"], b["reasons"]), ("skip", ["warning already expired"]))


class TextRules(unittest.TestCase):
    c = P.cfg({"X7_STATE": "/tmp/none.json"})
    good = f"TORNADO WARNING: Tomball, TX, 5:15 to 5:45 PM CST.\n\nA rotating storm is moving NE at 35 mph.\n\nTake cover. Live map: https://blackout.network/map?story={SID}&s=x\n\n#Tomball #Texas #USA #Tornado"
    pack = "5:15 5:45 35 mph"

    def test_good(self):
        self.assertTrue(P.text_ok(self.good, self.c, SID, self.pack)[0])

    def test_only_our_one_map_link(self):
        self.assertFalse(P.links_ok(self.good.replace(SID, "h-other"), self.c, SID))
        self.assertFalse(P.links_ok(self.good + " https://weather.gov/x", self.c, SID))
        self.assertFalse(P.links_ok(self.good.replace("Take cover.", "See weather.gov."), self.c, SID))
        self.assertFalse(P.links_ok(self.good.replace("https://blackout.network/map?story=" + SID + "&s=x", ""), self.c, SID))

    def test_no_attribution_no_source_tags_no_latest(self):
        self.assertFalse(P.text_ok(self.good.replace("A rotating", "According to the NWS, a rotating"), self.c, SID, self.pack)[0])
        self.assertFalse(P.text_ok(self.good + " #NWS", self.c, SID, self.pack)[0])
        self.assertFalse(P.text_ok(self.good + " #latest", self.c, SID, self.pack)[0])

    def test_numbers_must_be_grounded(self):
        self.assertFalse(P.text_ok(self.good.replace("35 mph", "60 mph"), self.c, SID, self.pack)[0])

    def test_link_counts_23(self):
        self.assertEqual(P.x_len("a https://blackout.network/map?story=h-1234567890&s=x"), 2 + 23)


class Eligibility(unittest.TestCase):
    c = P.cfg({"X7_STATE": "/tmp/none.json"})

    def test_watches_never_post(self):
        w = dict(ITEM, h="Tornado Watch issued December 3 at 1:05PM CST until December 3 at 9:00PM CST by NWS Storm Prediction Center")
        self.assertEqual(P.eligible(w, self.c), (False, "watch"))
        self.assertTrue(P.eligible(ITEM, self.c)[0])

    def test_rank_and_category(self):
        self.assertFalse(P.eligible(dict(ITEM, r=6), self.c)[0])
        self.assertTrue(P.eligible(dict(ITEM, k="quake"), self.c)[0])       # eq_x / ufo_x are retired: a rank 7+ quake is judged like any other story
        self.assertFalse(P.eligible(dict(ITEM, k="quake", r=5), self.c)[0])
        with mock.patch.dict(os.environ, {"X7_EXCLUDE_KINDS": "quake,uap"}):
            self.assertFalse(P.eligible(dict(ITEM, k="quake"), self.c)[0])
            self.assertFalse(P.eligible(dict(ITEM, k="uap"), self.c)[0])

    def test_floors_cannot_be_lowered_by_env(self):
        c = P.cfg({"X7_MIN_RANK": "3", "X7_MAX_AGE_MIN": "600"})
        self.assertEqual(c["min_rank"], 7); self.assertEqual(c["max_age_min"], 120.0)

    def test_hard_gate_is_the_last_word(self):
        c = P.cfg({}); now = NOW; link = P.map_link(c, SID)
        good = {"id": SID, "rank": 7, "fs": now - 600, "text": "TORNADO WARNING. Live map: " + link + " #Harris", "image": JPG}
        self.assertEqual(P.hard_gate(c, good, now), "")
        self.assertIn("rank", P.hard_gate(c, dict(good, rank=6), now))
        self.assertEqual(P.hard_gate(c, dict(good, fs=now - 121 * 60), now), "story too old")
        self.assertEqual(P.hard_gate(c, dict(good, fs=None), now), "no first-seen time")
        self.assertEqual(P.hard_gate(c, dict(good, image=None), now), "no image")
        self.assertEqual(P.hard_gate(c, dict(good, image=b"png"), now), "no image")
        self.assertEqual(P.hard_gate(c, dict(good, text="TORNADO WARNING. #Harris"), now), "story link missing or wrong")
        self.assertEqual(P.hard_gate(c, dict(good, text=good["text"] + " https://example.com"), now), "story link missing or wrong")

    def test_publish_record_blocks_stale_or_imageless_even_when_approved(self):
        c = P.cfg({"X7_STATE": "/tmp/none.json"}); st = P.new_state()
        with mock.patch.object(P, "publish") as pub, mock.patch.object(P, "log_event"), mock.patch.object(P, "save_state"):
            b = {"id": SID, "rank": 7, "fs": NOW - 3 * 3600, "text": "x " + P.map_link(c, SID), "image": JPG, "approved": True}
            self.assertIsNone(P._publish_record(c, st, b, NOW))
            b = dict(b, fs=NOW - 60, image=None)
            self.assertIsNone(P._publish_record(c, st, b, NOW))
            pub.assert_not_called()
            self.assertEqual([p["status"] for p in st["posts"]], ["blocked", "blocked"])

    def test_confidence_gate(self):
        self.assertEqual(P.confidence(95, [], None), 85.0)              # no vision: radar composite capped at 85
        self.assertEqual(P.confidence(95, [], 75), 75.0)                 # disagreement > 15: never above 79, min of the two
        self.assertEqual(P.confidence(90, [], 70), 70.0)
        self.assertEqual(P.confidence(95, [], 90), 90.0)
        self.assertEqual(P.confidence(95, ["watermark"], 99), 0.0)
        self.assertLess(P.score_mapcard({}, ITEM)[0], 80)               # a plain map card always goes to HOLD


class HoldLinks(unittest.TestCase):
    def test_signed_single_use_expiring(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, env(tmp)), mock.patch.object(P, "log_event"):
            c = P.cfg(); st = P.new_state(); exp = int(time.time()) + 600
            st["holds"]["a" * 20] = {"id": SID, "text": "t", "exp": exp, "status": "open", "ts": int(time.time())}
            P.save_state(c["state"], st)
            ap, sk = P.hold_links(c, "a" * 20, exp)
            self.assertTrue(ap.startswith("https://blackout-scanner.onrender.com/x7/decide?h="))
            sig = ap.split("&s=")[1]
            self.assertEqual(P.decide("a" * 20, "approve", exp, "0" * 32)[0], 403)
            self.assertEqual(P.decide("a" * 20, "skip", exp, sig)[0], 403)            # a signature is bound to its action
            self.assertEqual(P.decide("a" * 20, "approve", exp, sig)[0], 200)
            self.assertEqual(P.decide("a" * 20, "approve", exp, sig)[0], 409)         # single use
            self.assertEqual(len(P.load_state(c["state"])["queue"]), 1)
            self.assertEqual(P.decide("a" * 20, "approve", exp, sig, now=exp + 1)[0], 410)

    def test_get_only_shows_a_confirm_page(self):
        code, ctype, body = P.http_get("/x7/decide", {"h": ["a" * 20], "a": ["approve"], "e": ["1"], "s": ["x"]})
        self.assertEqual(code, 200); self.assertIn(b"method=post", body); self.assertIn(b"does nothing on its own", body)


class Polling(unittest.TestCase):
    def _build(self, decision="post", conf=90.0):
        def b(it, c, st, opener=None, now=None):
            return {"id": it["id"], "rank": 7, "k": "weather", "headline": it["h"], "link": P.map_link(c, it["id"]), "text": "T " + P.map_link(c, it["id"]),
                    "decision": decision, "reasons": [], "scores": {}, "confidence": conf, "image": JPG, "image_meta": {}, "ws": {}, "cluster": "nws|Tornado Warning|TX"}
        return b

    def test_first_boot_seeds_then_dry_run_never_publishes(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, env(tmp, X7_DRY_RUN="1")), mock.patch.object(P, "log_event"), \
                mock.patch.object(P, "build", self._build()), mock.patch.object(P, "publish") as pub:
            self.assertEqual(P.poll_once(items=[ITEM], now=NOW)["seeded"], 1)
            fresh = mk("h-new1")
            out = P.poll_once(items=[ITEM, fresh], now=NOW + 60)
            self.assertEqual(out["dry"], ["T " + P.map_link(P.cfg(), "h-new1")]); pub.assert_not_called()

    def test_live_posts_once_and_clusters(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, env(tmp)), mock.patch.object(P, "log_event"), \
                mock.patch.object(P, "build", self._build()), mock.patch.object(P, "publish", return_value="1999") as pub, \
                mock.patch("eq_x_poster.creds", return_value=("oauth1", {"k": 1})):
            P.poll_once(items=[], now=NOW)
            a, b = mk("h-a1"), mk("h-b2")
            out = P.poll_once(items=[a, b], now=NOW + 60)
            self.assertEqual(out["posted"], ["1999"]); self.assertEqual(pub.call_count, 1)      # same event + state within the hour: one post
            out = P.poll_once(items=[a, b], now=NOW + 120)
            self.assertEqual(out["posted"], []); self.assertEqual(pub.call_count, 1)

    def test_below_gate_holds_and_nothing_posts(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, env(tmp)), mock.patch.object(P, "log_event"), \
                mock.patch.object(P, "build", self._build("hold", 72.0)), mock.patch.object(P, "publish") as pub, \
                mock.patch.object(P, "node_call", return_value={"mail": "resend"}) as nc, mock.patch("eq_x_poster.creds", return_value=("oauth1", {"k": 1})):
            P.poll_once(items=[], now=NOW)
            out = P.poll_once(items=[mk("h-c3")], now=NOW + 60)
            self.assertEqual(out["held"], ["h-c3"]); pub.assert_not_called()
            payload = nc.call_args[0][2]
            self.assertEqual(payload["kind"], "hold"); self.assertIn("/x7/decide?", payload["hold"]["approve"])

    def test_waits_for_cd82_story_page(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, env(tmp, X7_REQUIRE_S4="1")), mock.patch.object(P, "log_event"), \
                mock.patch.object(P, "build", self._build()), mock.patch.object(P, "publish") as pub, mock.patch.object(P, "story_page_ready", return_value=False), \
                mock.patch.object(P, "_defer_for_web", return_value=True) as defer, mock.patch("eq_x_poster.creds", return_value=("oauth1", {"k": 1})):
            P.poll_once(items=[], now=NOW)
            out = P.poll_once(items=[mk("h-d4")], now=NOW + 60)
            self.assertEqual(out["posted"], []); pub.assert_not_called()
            # t623u: the card is built while the page is awaited; a page that is not 200 yet DEFERS the built post (retried every poll), it never posts to a dead page
            self.assertEqual(defer.call_count, 1); self.assertEqual(defer.call_args[0][1]["id"], "h-d4")

    def test_page_never_live_and_too_old_to_defer_posts_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, env(tmp, X7_REQUIRE_S4="1")), mock.patch.object(P, "log_event"), \
                mock.patch.object(P, "build", self._build()), mock.patch.object(P, "publish") as pub, mock.patch.object(P, "story_page_ready", return_value=False), \
                mock.patch.object(P, "_defer_for_web", return_value=False), mock.patch("eq_x_poster.creds", return_value=("oauth1", {"k": 1})):
            P.poll_once(items=[], now=NOW)
            out = P.poll_once(items=[mk("h-d5")], now=NOW + 60)
            self.assertEqual(out["posted"], []); pub.assert_not_called()

    def test_wire_x_poster_stands_down_when_x7_is_live(self):
        import wire_x_poster as WX
        with mock.patch.object(P, "x7_live", return_value=True), tempfile.TemporaryDirectory() as tmp:
            e = {"WIRE_X_STATE": os.path.join(tmp, "w.json"), "WIRE_X_ENABLED": "1"}
            WX.save_state(e["WIRE_X_STATE"], {**WX.new_state(), "seeded": True})
            out = WX.poll_once(requests=object(), env=e, now=NOW, items=[mk("h-e5", r=8)])
            self.assertTrue(out.get("deferred")); self.assertEqual(out["posted"], [])


class TagsAndNode(unittest.TestCase):
    def test_nws_office_is_not_a_place(self):
        import wire_tags as W
        self.assertEqual(W.nws_office_fix(ITEM["tg"], ITEM), ["#HarrisCounty", "#Texas", "#USA", "#SevereWeather", "#Tornado", "#WeatherAlert"])
        it = dict(ITEM, loc="6 counties in Southeast Texas, USA", tg=["#Galveston", "#Texas", "#USA", "#Tornado", "#NWS"])
        self.assertEqual(W.nws_office_fix(it["tg"], it), ["#Texas", "#USA", "#Tornado"])
        it = dict(ITEM, loc="Galveston, TX, USA", tg=["#Galveston", "#Texas"])
        self.assertEqual(W.nws_office_fix(it["tg"], it), ["#GalvestonCounty", "#Texas"])

    def test_hold_email_is_escaped_and_never_echoes_the_recipient(self):
        h = {"hid": "a" * 20, "id": SID, "rank": 7, "headline": "<b>x</b>", "text": "<script>", "confidence": 72,
             "approve": "https://blackout-scanner.onrender.com/x7/decide?h=a&a=approve", "skip": "https://blackout-scanner.onrender.com/x7/decide?h=a&a=skip",
             "image_url": "https://blackout-scanner.onrender.com/x7/img/a.jpg"}
        subj, body, text = N.hold_email(h)
        self.assertNotIn("<script>", body); self.assertIn("&lt;script&gt;", body)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(N, "LOG_DIRS", (tmp,)), mock.patch.dict(os.environ, {"X7_HOLD_TO": "ops@example.com"}):
            code, out = N.handle({"kind": "hold", "hold": h})
            self.assertEqual(code, 200); self.assertNotIn("example.com", json.dumps(out))
            self.assertEqual(N.handle({"kind": "hold", "hold": dict(h, approve="https://evil.example/x7/")})[0], 400)
            self.assertEqual(N.handle({"kind": "log", "rec": {"event": "x"}}), (200, {"ok": True}))


class CountyTags(unittest.TestCase):
    """t521u: no city in the alert -> every named county plus the full state and #USA. A city is never invented; the guards stay."""
    FIX2 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "x7_alert_tor_rankin_scott_smith.json")
    IT = {"id": "h-86f254dcdd251d", "t": "2026-12-04T16:00:56Z", "fs": "2026-12-04T16:00:56Z", "k": "weather", "r": 7, "loc": "3 counties in Central Mississippi, USA",
          "h": "Tornado Warning for 3 counties in Central Mississippi, USA, MS until 11:00AM CST"}

    def compose(self, pk, it=None):
        it = it or self.IT; c = P.cfg({"X7_STATE": "/tmp/none.json"})
        with mock.patch.object(P, "spc_why", lambda opener=None: ("", "")), mock.patch.dict(os.environ, {"XAI_API_KEY": ""}):
            return P.compose_nws(it, pk, c, P.new_state(), P.map_link(c, it["id"]))

    def test_the_mississippi_post_names_its_counties(self):
        with open(self.FIX2) as f: pk = P.nws_pack(json.load(f))
        text, ws, tags, city, _ = self.compose(pk)
        self.assertIsNone(city)                                                                  # nothing invented: the alert names no town inside the area
        self.assertEqual(text.split("\n\n")[-1], "#RankinCounty #ScottCounty #SmithCounty #Mississippi #USA #Tornado #SevereWeather")
        self.assertLessEqual(P.x_len(text), 280)
        ok, why = P.text_ok(text, P.cfg({}), self.IT["id"], pk["desc"] + " " + pk["headline"] + " " + self.IT["h"]); self.assertTrue(ok, why)

    def test_a_city_in_the_alert_keeps_the_old_tags(self):
        with open(FIX) as f: pk = P.nws_pack(json.load(f))
        text, ws, tags, city, _ = self.compose(pk, ITEM)
        self.assertEqual(text.split("\n\n")[-1], "#Tomball #Texas #USA #Tornado #SevereWeather")

    def test_county_tag_guards(self):
        base = {"states": ["MS"], "counties": ["Hinds", "Hinds County", "Saint Clair", "Coastal Waters", "Zone 12", "Rankin"]}
        self.assertEqual(P.county_tags(base), ["#HindsCounty", "#SaintClairCounty", "#RankinCounty"])
        self.assertEqual(P.county_tags({"states": ["LA"], "counties": ["Orleans", "St. Tammany"]}), ["#OrleansParish", "#StTammanyParish"])
        self.assertEqual(P.county_tags({"states": ["AK"], "counties": ["Kenai Peninsula"]}), [])
        self.assertEqual(P.county_tags({"states": [], "counties": ["Hinds"]}), [])
        self.assertEqual(P.county_tags({"states": ["TX"], "counties": ["Café"]}), ["#CafeCounty"])
        self.assertEqual(len(P.county_tags({"states": ["TX"], "counties": ["Ada","Bee","Cal","Dee","Eve","Fay","Gus","Hal","Ivy"]})), P.MAX_COUNTY_TAGS)

    def test_tight_posts_drop_event_tags_then_extra_counties_never_state_or_usa(self):
        pk = {"states": ["MS"], "counties": ["Alpha", "Bravo", "Charlie", "Delta", "Echo"]}
        tags = P.nws_tags(pk, None, ["#Tornado", "#SevereWeather"])
        self.assertEqual(tags, ["#AlphaCounty", "#BravoCounty", "#CharlieCounty", "#DeltaCounty", "#EchoCounty", "#Mississippi", "#USA", "#Tornado"]); self.assertIn("#Mississippi", tags); self.assertLessEqual(len(tags), P.MAX_TAGS)
        sets = P.tag_sets(tags, ["#Tornado", "#SevereWeather"], pk, None)
        for s_ in sets: self.assertTrue({"#Mississippi", "#USA", "#AlphaCounty"} <= set(s_), s_)
        self.assertEqual(sets[-1], ["#AlphaCounty", "#Mississippi", "#USA"])


if __name__ == "__main__":
    unittest.main()
