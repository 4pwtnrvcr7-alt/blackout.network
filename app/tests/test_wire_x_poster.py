"""All-category /wire -> X poster (Dec 2 2026, Matt t309u-t310u): 18 4K cards, quake / uap excluded, Rank 5+ floor, 100/day cap, pacing,
dedupe, first-boot seeding (no backlog), strict no-URL / no-domain guard, xAI write-up + grounding + budget + template fallback, live path
with a fake X (no Media Metadata call), long-text refusal -> one short retry."""
import io, json, os, re, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import wire_x_poster as W

NOW = 1795000000.0          # 2026-11-17 ~ 07:46 UTC
SIGN = "Live updates at blackout.network"
ALL18 = ["conflict", "politics", "scandal", "unrest", "crime", "deaths", "people", "patents", "disease", "weather", "wreck", "infra",
         "hazard", "space", "cyber", "markets", "faith", "other"]


def iso(ts): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def item(i=1, k="conflict", r=5, minutes_ago=10, h=None, s="", d="", loc="Taraba State, Nigeria", src=None, link=None, tg=None, n=1):
    h = h or f"Over {700 + i} killed, {50 + i} villages destroyed in three months in Taraba region story {i}"
    return {"id": f"h-{i:04d}", "t": iso(NOW - minutes_ago * 60), "fs": iso(NOW - minutes_ago * 60), "h": h, "s": s, "d": d, "k": k, "r": r,
            "loc": loc, "n": n, "src": src or ["Premium Times Nigeria"], "l": [{"s": "x", "u": link or f"https://www.example.com/story/{i}?utm=x"}],
            "tg": tg if tg is not None else ["#TarabaState", "#Nigeria", "#Conflict", "#WorldNews", "#Geopolitics", "#NationalSecurity"], "g": "af"}


class FakeResp:
    def __init__(self, code=200, js=None): self.status_code, self._js, self.text = code, js or {}, json.dumps(js or {})
    def json(self): return self._js


class FakeX:
    def __init__(self, tweet=200, long_refused=False, boom=False):
        self.calls, self.tweet, self.long_refused, self.boom, self.texts = [], tweet, long_refused, boom, []
    def post(self, url, **kw):
        self.calls.append(url)
        if url.endswith("/2/media/upload"):
            assert kw["data"]["media_category"] == "tweet_image"
            return FakeResp(200, {"data": {"id": "111"}})
        if url.endswith("/2/tweets"):
            t = kw["json"]["text"]; self.texts.append(t)
            assert kw["json"]["media"]["media_ids"] == ["111"]
            if self.boom: raise TimeoutError("t")
            if self.long_refused and len(t) > 280: return FakeResp(403, {"detail": "text too long"})
            return FakeResp(self.tweet, {"data": {"id": str(900 + len(self.texts))}})
        raise AssertionError("unexpected endpoint " + url)       # e.g. a Media Metadata call
    def get(self, url, **kw): raise AssertionError("no fetch in tests")


class FakeOpener:
    """Stands in for urllib.request.urlopen against xAI."""
    def __init__(self, body=None, err=None, ticks=1500000):
        self.body, self.err, self.ticks, self.reqs = body, err, ticks, []
    def __call__(self, req, timeout=None):
        self.reqs.append(json.loads(req.data))
        if self.err: raise self.err
        js = {"choices": [{"message": {"content": json.dumps(self.body)}}], "usage": {"prompt_tokens": 400, "completion_tokens": 90, "cost_in_usd_ticks": self.ticks}}
        return io.BytesIO(json.dumps(js).encode())


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.env = {"WIRE_X_ENABLED": "1", "WIRE_X_STATE": os.path.join(self.tmp, "st.json"), "WIRE_X_IMAGE_DIR": os.path.join(self.tmp, "img"),
                    "X_API_KEY": "k", "X_API_SECRET": "s", "X_ACCESS_TOKEN": "t", "X_ACCESS_TOKEN_SECRET": "ts", "WIRE_X_AI": "0",
                    "WIRE_X_MIN_GAP_S": "0", "WIRE_X_MAX_PER_HOUR": "1000", "WIRE_X_MAX_PER_POLL": "1000"}
        os.environ.pop("XAI_API_KEY", None)
    def seed(self, items=()):
        out = W.poll_once(requests=FakeX(), env=self.env, now=NOW - 3600, items=list(items))
        self.assertEqual(out["posted"], []); return out


ROTATING = ["conflict", "politics", "scandal", "unrest", "crime", "deaths", "people", "patents", "disease", "weather", "wreck", "infra",
            "hazard", "space", "cyber", "markets", "faith", "other"]     # Batch 1+2 (pt315u) + Batch 3 (t318u): all 18 x 10


class Cards(unittest.TestCase):
    def test_all_180_cards_are_4096_and_under_5mb(self):
        self.assertEqual(sorted(W.CATS), sorted(ALL18))
        ok, bad = W.check_cards(tempfile.mkdtemp())
        self.assertEqual(bad, {}); self.assertEqual(len(ok), 18)
        for k, (w, h, b, n) in ok.items():
            self.assertEqual((w, h), (4096, 4096), k); self.assertLess(b, 5 * 1024 * 1024, k); self.assertGreater(b, 500000, k)
            self.assertEqual(n, 10, k)
        self.assertEqual(sum(v[3] for v in ok.values()), 180)
        self.assertEqual(W.rotation_summary(ok), "180+0=180 cards across 18 categories (18 rotating, 0 single)")
        self.assertEqual(W.full_set(ok, bad), (True, []))
    def test_full_set_flags_short_or_bad_categories(self):
        ok, _ = W.check_cards(tempfile.mkdtemp())
        part = dict(ok); part["faith"] = (4096, 4096, 1, 1); del part["other"]
        self.assertEqual(W.full_set(part), (False, ["faith", "other"]))
        self.assertFalse(W.full_set(ok, {"space": "bad jpeg"})[0])
    def test_all_18_topics_have_10_distinct_valid_jpegs(self):
        for k in ROTATING:
            files = W.card_files(k); self.assertEqual(len(files), 10, k)
            self.assertTrue(files[0].endswith(f"{k}.jpg.b64"), k)       # card 01 = the approved v2 card
            seen = set()
            for i in range(10):
                raw = W.card_bytes(k, i)
                self.assertEqual(raw[:2], b"\xff\xd8", k); self.assertEqual(raw[-2:], b"\xff\xd9", k)
                self.assertEqual(W.jpeg_size(raw), (4096, 4096), (k, i)); self.assertLess(len(raw), 5 * 1024 * 1024)
                seen.add(hash(raw))
            self.assertEqual(len(seen), 10, k)
    def test_card_materialises_as_real_jpeg(self):
        d = tempfile.mkdtemp()
        p = W.card_path("cyber", d)
        with open(p, "rb") as f: raw = f.read()
        self.assertEqual(raw[:2], b"\xff\xd8"); self.assertEqual(W.jpeg_size(raw), (4096, 4096))
        p7 = W.card_path("conflict", d, 6)
        self.assertTrue(p7.endswith("wire-x-conflict-07.jpg"))
        with open(p7, "rb") as f: self.assertEqual(f.read(), W.card_bytes("conflict", 6))
    def test_drop_in_folder_and_own_01(self):
        a = tempfile.mkdtemp()
        with open(os.path.join(a, "space.jpg.b64"), "w") as f: f.write("AA==")
        self.assertEqual(len(W.card_files("space", a)), 1)
        os.makedirs(os.path.join(a, "space"))
        for i in (2, 3):
            with open(os.path.join(a, "space", f"{i:02d}.jpg.b64"), "w") as f: f.write("AA==")
        self.assertEqual([os.path.basename(x) for x in W.card_files("space", a)], ["space.jpg.b64", "02.jpg.b64", "03.jpg.b64"])
        with open(os.path.join(a, "space", "01.jpg.b64"), "w") as f: f.write("AA==")
        self.assertEqual([os.path.basename(x) for x in W.card_files("space", a)], ["01.jpg.b64", "02.jpg.b64", "03.jpg.b64"])
        self.assertEqual(W.card_files("faith", a), [])


HEADS = ["Artillery strikes hit fuel depot near northern border crossing overnight",
         "Drone swarm intercepted above coastal naval base say defense officials",
         "Ceasefire talks collapse as delegations walk out of Geneva meeting",
         "Militia seizes airport terminal after two days of heavy street fighting",
         "Refugee convoy shelled on mountain highway leaving dozens wounded",
         "Navy frigate damaged by sea mine while escorting grain freighters",
         "Rebel commander captured in dawn raid on riverside compound",
         "Missile barrage targets power stations across three eastern provinces",
         "Peacekeepers pull out of buffer zone after mortar attack on outpost",
         "Tank column advances toward capital as government declares emergency",
         "Special forces rescue hostages from jungle camp after month long siege",
         "Solar flare triggers radio blackout across Pacific aviation routes",
         "Geomagnetic storm watch issued as coronal mass ejection heads toward Earth"]


class Rotation(Base):
    def post(self, i, k, now):
        fx = FakeX()
        h = HEADS[i - 1]
        it = item(i, k=k, r=6, h=h, loc=f"Place {i}"); it["t"] = it["fs"] = iso(now - 300)
        out = W.poll_once(requests=fx, env=self.env, now=now, items=[it])
        self.assertEqual(len(out["posted"]), 1, out); return out
    def test_cycles_all_10_without_repeat_and_persists_across_restarts(self):
        self.seed()
        uploads = []
        real = W.X.upload_image
        def spy(req, kind, cr, path): uploads.append(os.path.basename(path)); return real(req, kind, cr, path)
        W.X.upload_image = spy
        try:
            for i in range(1, 11):
                if i == 5: W.STATUS.update(posted=0)       # simulated restart: module state gone, only the state file survives
                self.post(i, "conflict", NOW + i * 600)
            self.post(11, "conflict", NOW + 11 * 600)
            self.post(12, "space", NOW + 12 * 600); self.post(13, "space", NOW + 13 * 600)
        finally:
            W.X.upload_image = real
        conf = [u for u in uploads if "conflict" in u]
        self.assertEqual(conf[:10], [f"wire-x-conflict-{n:02d}.jpg" for n in range(1, 11)])
        self.assertEqual(len(set(conf[:10])), 10)
        self.assertEqual(conf[10], "wire-x-conflict-01.jpg")      # cycle wraps after all 10
        for a, b in zip(conf, conf[1:]): self.assertNotEqual(a, b)
        self.assertEqual([u for u in uploads if "space" in u], ["wire-x-space-01.jpg", "wire-x-space-02.jpg"])   # independent per-category index
        with open(self.env["WIRE_X_STATE"]) as f: st = json.load(f)
        self.assertEqual(st["card_idx"]["conflict"], 1); self.assertEqual(st["card_idx"]["space"], 2)
    def test_restart_resumes_from_state_file(self):
        st = W.new_state(); st["seeded"] = True; st["card_idx"] = {"politics": 6}
        W.save_state(self.env["WIRE_X_STATE"], st)
        self.assertEqual(W.pick_card(W.load_state(self.env["WIRE_X_STATE"]), "politics"), (6, 10))
        self.assertEqual(W.pick_card(W.new_state(), "politics"), (0, 10))
        s2 = W.new_state(); W.advance_card(s2, "infra", 9, 10); self.assertEqual(s2["card_idx"]["infra"], 0)
    def test_failed_post_does_not_advance(self):
        self.seed()
        fx = FakeX(tweet=400)
        W.poll_once(requests=fx, env=self.env, now=NOW, items=[item(1, k="crime", r=6, h="Police arrest suspect after armed robbery at downtown bank branch today")])
        with open(self.env["WIRE_X_STATE"]) as f: st = json.load(f)
        self.assertEqual((st.get("card_idx") or {}).get("crime", 0), 0)


class Scope(Base):
    def test_quake_and_uap_never_eligible(self):
        c = W.cfg(self.env)
        for k in ("quake", "uap"):
            self.assertNotIn(k, W.CATS); self.assertNotIn(k, c["cats"]); self.assertFalse(W.eligible(item(k=k, r=9), c))
        c2 = W.cfg({**self.env, "WIRE_X_CATS": "quake,uap,cyber"})
        self.assertEqual(c2["cats"], ["cyber"])
    def test_rank_floor(self):
        c = W.cfg(self.env)
        self.assertEqual(c["min_rank"], 5)
        self.assertFalse(W.eligible(item(r=4), c)); self.assertFalse(W.eligible(item(r=0), c))
        self.assertTrue(W.eligible(item(r=5), c)); self.assertTrue(W.eligible(item(r=9), c))
        self.assertTrue(W.eligible(item(r=4), W.cfg({**self.env, "WIRE_X_MIN_RANK": "4"})))
    def test_defaults(self):
        c = W.cfg({})
        self.assertFalse(c["enabled"]); self.assertEqual(c["max_per_day"], 100); self.assertEqual(c["min_rank"], 5)
        self.assertEqual(c["model"], "grok-4.3"); self.assertAlmostEqual(c["xai_max_usd"], 1.0)
        self.assertGreaterEqual(c["min_gap_s"], 120)
    def test_poll_posts_only_rank5_plus_and_never_quake_uap(self):
        self.seed()
        fx = FakeX()
        its = [item(1, r=4), item(2, k="quake", r=8, h="M 6.1 earthquake strikes off the coast of northern Japan today"),
               item(3, k="uap", r=7, h="Pilots report unidentified object over the Atlantic Ocean today"), item(4, k="cyber", r=6, h="Ransomware attack shuts hospital systems across three states this morning")]
        out = W.poll_once(requests=fx, env=self.env, now=NOW, items=its)
        self.assertEqual(len(out["posted"]), 1)
        self.assertTrue(fx.texts[0].startswith("CYBER THREAT DETECTED"))


class Seeding(Base):
    def test_first_boot_seeds_and_posts_nothing(self):
        fx = FakeX()
        its = [item(i, r=7) for i in range(1, 30)]
        out = W.poll_once(requests=fx, env=self.env, now=NOW, items=its)
        self.assertEqual(out["seeded"], 29); self.assertEqual(out["posted"], []); self.assertEqual(fx.calls, [])
        out = W.poll_once(requests=fx, env=self.env, now=NOW + 90, items=its)          # same backlog again: still nothing
        self.assertEqual(out["posted"], []); self.assertEqual(fx.calls, [])
        out = W.poll_once(requests=fx, env=self.env, now=NOW + 180, items=its + [item(99, r=5, minutes_ago=1)])
        self.assertEqual(len(out["posted"]), 1)
    def test_unreachable_wire_at_boot_posts_nothing(self):
        class Down(FakeX):
            def get(self, url, **kw): return FakeResp(503, {})
        out = W.poll_once(requests=Down(), env=self.env, now=NOW)
        self.assertIn("unreachable", out["error"]); self.assertIsNone(W.load_state(self.env["WIRE_X_STATE"]))


class Caps(Base):
    def test_daily_cap_100(self):
        self.seed()
        fx = FakeX()
        import random
        rnd = random.Random(7); words = [f"w{chr(97 + a)}{chr(97 + b)}{chr(97 + c)}" for a in range(26) for b in range(26) for c in range(3)]
        its = [item(i, r=5, h=" ".join(rnd.sample(words, 9)).capitalize(), tg=None) for i in range(1, 131)]
        posted = 0
        for j in range(0, 130, 10):
            posted += len(W.poll_once(requests=fx, env=self.env, now=NOW + j, items=its[j:j + 10])["posted"])
        self.assertEqual(posted, 100)
        st = W.load_state(self.env["WIRE_X_STATE"]); self.assertEqual(W.sent_today(st, NOW + 200), 100)
    def test_pacing_gap_and_hour_cap_and_rank_order(self):
        env = {**self.env, "WIRE_X_MIN_GAP_S": "150", "WIRE_X_MAX_PER_POLL": "1", "WIRE_X_MAX_PER_HOUR": "2"}
        W.poll_once(requests=FakeX(), env=env, now=NOW - 3600, items=[])
        fx = FakeX()
        its = [item(1, r=5, h="Flooding forces evacuations across river towns overnight in the north"),
               item(2, r=8, h="Missile strike hits power station leaving the city without electricity"),
               item(3, r=6, h="Mass protest blocks the capital's main highway for a second straight day")]
        self.assertEqual(len(W.poll_once(requests=fx, env=env, now=NOW, items=its)["posted"]), 1)
        self.assertIn("Missile strike", fx.texts[0])                               # highest rank first
        self.assertEqual(W.poll_once(requests=fx, env=env, now=NOW + 60, items=its)["posted"], [])   # 150 s gap
        self.assertEqual(len(W.poll_once(requests=fx, env=env, now=NOW + 160, items=its)["posted"]), 1)
        self.assertIn("Mass protest", fx.texts[1])
        self.assertEqual(W.poll_once(requests=fx, env=env, now=NOW + 400, items=its)["posted"], [])  # hourly soft cap 2
    def test_stale_story_never_posts(self):
        self.seed()
        out = W.poll_once(requests=FakeX(), env=self.env, now=NOW, items=[item(1, r=9, minutes_ago=600)])
        self.assertEqual(out["posted"], [])


class Dedupe(Base):
    def test_same_id_url_or_headline_never_reposts(self):
        self.seed()
        fx = FakeX()
        a = item(1, r=6)
        self.assertEqual(len(W.poll_once(requests=fx, env=self.env, now=NOW, items=[a])["posted"]), 1)
        same_url = item(2, r=6, h="Completely different words for the same piece of reporting here", link="http://example.com/story/1")
        same_head = item(3, r=6, h=a["h"].upper() + "!!", link="https://other.test/x")
        near = item(4, r=6, h="Over 701 killed, 51 villages destroyed in three months in Taraba region story 1 - update", link="https://o.test/n")
        for it in (a, same_url, same_head, near):
            self.assertEqual(W.poll_once(requests=fx, env=self.env, now=NOW + 600, items=[it])["posted"], [], it["id"])
        self.assertEqual(len(fx.texts), 1)
    def test_ambiguous_create_is_never_retried(self):
        self.seed()
        fx = FakeX(boom=True)
        W.poll_once(requests=fx, env=self.env, now=NOW, items=[item(1, r=6)])
        W.poll_once(requests=fx, env=self.env, now=NOW + 600, items=[item(1, r=6)])
        self.assertEqual(len(fx.texts), 1)


URLS = ["Read more at https://www.reuters.com/world/africa/x-2026-12-02/ now", "see http://bbc.co.uk/news", "via www.aljazeera.com today",
        "HTTPS://EXAMPLE.ORG/A", "hxxps://evil.test/x", "per reuters.com and apnews.com", "from bbc.co.uk", "agency foo.gov said",
        "group bar.org says", "blackout.network has it", "BLACKOUT.NETWORK", "Blackout.Network", "sub.domain.example.io/path?q=1",
        "mail press@agency.gov.uk", "news.sky.com", "t.co/abc", "x.com/BlkoutNtw", "nytimes.com.", "(cnn.com)", "theguardian.co.uk,",
        "weather.gov", "example . com", "example[.]com", "Foo(dot)net", "fullwidth\uff0ecom ex\uff0ecom", "zero\u200bwidth.com",
        "dw.de and lemonde.fr and elpais.es", "site.news", "my.app", "data.ai", "stats.xyz", "earthquake.usgs.gov"]


class NoLinks(unittest.TestCase):
    def test_sanitize_strips_every_url_and_domain(self):
        for s in URLS:
            out = W.sanitize(s)
            self.assertFalse(W.has_link(out), (s, out))
            self.assertNotRegex(out.lower(), r"https?|www\.|\.(com|org|gov|net|uk|io|network|news|app|ai|xyz|de|fr|es|co)\b", (s, out))
    def test_has_link_detects(self):
        for s in URLS[:21]:
            self.assertTrue(W.has_link(s), s)
        self.assertFalse(W.has_link("Over 700 killed in Taraba, a senator said. M5.0 and 3.5 km deep; U.S. and No.1 e.g. a.m. " + SIGN))
    def test_sentence_glue_is_split_not_dropped(self):
        self.assertEqual(W.sanitize("Police said.The suspect fled"), "Police said. The suspect fled")
        self.assertEqual(W.sanitize("St.Louis"), "St. Louis")
        self.assertEqual(W.sanitize("U.S. officials"), "US officials")
        self.assertEqual(W.sanitize("ask @someone now"), "ask someone now")
    def test_text_ok_refuses_any_link(self):
        good = W.assemble("HEALTH ALERT \u2014 Uganda", "Officials confirmed 12 cases.", ["#Uganda", "#Africa", "#Ebola", "#Outbreak", "#Health"])
        self.assertTrue(W.text_ok(good, 600))
        for bad in ("see bbc.com", "https://t.co/x", "blackout.network", "www.x"):
            self.assertFalse(W.text_ok(good.replace("12 cases.", "12 cases " + bad), 600), bad)
        self.assertFalse(W.text_ok(good.replace(SIGN, ""), 600))
        self.assertFalse(W.text_ok(W.assemble("H", "Body text here.", ["#A1", "#B1"]), 600))        # fewer than 5 tags
    def test_composed_post_with_hostile_inputs_is_clean(self):
        it = item(1, r=7, h="Hack at bank.com exposes data, see https://bank.com/notice", s="Details at www.bank.com/help and security@bank.com. Reuters.com reported more.",
                  src=["reuters.com", "BBC News", "apnews.com"], tg=["#Bank.com", "#Cyber", "#DataBreach", "#USA", "#Hack", "#Latest"], loc="www.site.com, USA")
        for ai in ("0", "1"):
            os.environ["XAI_API_KEY"] = "test-key"
            op = FakeOpener({"body": "Hackers breached bank.com systems, see https://bank.com. Officials at bank.com said data was exposed.", "entities": ["Reuters.com"]})
            t, how = W.compose(it, W.cfg({"WIRE_X_AI": ai}), W.new_state(), opener=op)
            os.environ.pop("XAI_API_KEY", None)
            self.assertIsNotNone(t)
            self.assertFalse(W.has_link(t), t); self.assertNotIn("http", t.lower()); self.assertNotIn(".com", t.lower())
            self.assertTrue(t.endswith(SIGN)); self.assertTrue(W.text_ok(t, 600))


class Writeup(unittest.TestCase):
    def setUp(self):
        os.environ["XAI_API_KEY"] = "test-key"
        self.it = item(1, r=6, h="Over 700 killed, 50 villages destroyed in three months in Taraba \u2013 Senator",
                       s="Senator Jimkuta says the killings occurred mainly in Ussa and Takum Local Government Areas, citing a security report The post Over 700 killed, 50\u2026")
    def tearDown(self): os.environ.pop("XAI_API_KEY", None)
    def test_ai_writeup_format(self):
        op = FakeOpener({"body": "More than 700 people were killed and 50 villages destroyed over three months in Taraba State, Nigeria, according to Senator Jimkuta. "
                                 "He said the killings were concentrated in the Ussa and Takum Local Government Areas, citing a security report.", "entities": ["Jimkuta", "Invented Org"]})
        st = W.new_state()
        t, how = W.compose(self.it, W.cfg({}), st, opener=op)
        self.assertEqual(how, "ai")
        parts = t.split("\n\n")
        self.assertEqual(len(parts), 4)
        self.assertEqual(parts[0], "CONFLICT UPDATE \u2014 Taraba State, Nigeria")
        self.assertGreaterEqual(len(re.findall(r"[.!?](?:\s|$)", parts[1])), 2)
        tags = parts[2].split()
        self.assertTrue(5 <= len(tags) <= 7); self.assertTrue(all(re.fullmatch(r"#[A-Za-z][A-Za-z0-9]+", x) for x in tags))
        self.assertIn("#Jimkuta", tags); self.assertNotIn("#InventedOrg", tags)     # entities must appear in the story
        self.assertEqual(parts[3], SIGN); self.assertLessEqual(W.x_len(t), 600)
        req = op.reqs[0]
        self.assertEqual(req["model"], "grok-4.3"); self.assertEqual(req["reasoning_effort"], "none")
        self.assertAlmostEqual(st["xai"]["usd"], 0.00015, places=6)
    def test_invented_number_falls_back_to_template(self):
        op = FakeOpener({"body": "At least 950 people were killed in Taraba State over three months, the senator said. Officials expect more.", "entities": []})
        t, how = W.compose(self.it, W.cfg({}), W.new_state(), opener=op)
        self.assertEqual(how, "template"); self.assertNotIn("950", t)
    def test_xai_error_falls_back(self):
        t, how = W.compose(self.it, W.cfg({}), W.new_state(), opener=FakeOpener(err=TimeoutError("x")))
        self.assertEqual(how, "template"); self.assertTrue(W.text_ok(t, 600))
        self.assertIn("Over 700 killed, 50 villages destroyed in three months in Taraba", t)
        self.assertIn("Senator Jimkuta says the killings occurred mainly in Ussa and Takum", t)
        self.assertNotIn("The post", t); self.assertNotIn("Reported by", t); self.assertNotIn("Premium Times", t)
    def test_daily_budget_cap_uses_template_without_calling(self):
        st = W.new_state(); W._xai_today(st)["usd"] = 1.0
        op = FakeOpener({"body": "x", "entities": []})
        t, how = W.compose(self.it, W.cfg({}), st, opener=op)
        self.assertEqual(how, "template"); self.assertEqual(op.reqs, [])
    def test_no_key_uses_template(self):
        os.environ.pop("XAI_API_KEY", None)
        op = FakeOpener({"body": "x"})
        self.assertEqual(W.compose(self.it, W.cfg({}), W.new_state(), opener=op)[1], "template"); self.assertEqual(op.reqs, [])
    def test_short_limit_fits_280(self):
        t, _ = W.compose(self.it, W.cfg({}), W.new_state(), max_chars=280, opener=FakeOpener(err=TimeoutError()))
        self.assertLessEqual(W.x_len(t), 280); self.assertTrue(W.text_ok(t, 280))
    def test_every_category_header_and_fallback(self):
        for k in ALL18:
            it = item(1, k=k, r=5, tg=[], loc="")
            t, how = W.compose(it, W.cfg({"WIRE_X_AI": "0"}), W.new_state())
            self.assertTrue(t.startswith(W.CATS[k]), k); self.assertTrue(W.text_ok(t, 600), k)


class LivePath(Base):
    def test_live_post_uploads_card_and_never_calls_metadata(self):
        self.seed()
        fx = FakeX()
        out = W.poll_once(requests=fx, env=self.env, now=NOW, items=[item(1, k="disease", r=6, h="Ebola outbreak confirmed in two districts as health ministry deploys teams")])
        self.assertEqual(out["posted"], ["901"])
        self.assertEqual(fx.calls, ["https://api.x.com/2/media/upload", "https://api.x.com/2/tweets"])
        self.assertTrue(all("metadata" not in u for u in fx.calls))
    def test_long_text_refused_retries_once_short(self):
        self.seed()
        fx = FakeX(long_refused=True)
        long_d = ("The health ministry confirmed the outbreak in two districts on Tuesday. Rapid response teams were deployed to both districts. "
                  "Contact tracing is under way in nearby villages and schools. Officials urged residents to report symptoms at once.")
        out = W.poll_once(requests=fx, env=self.env, now=NOW, items=[item(1, k="disease", r=6, h="Ebola outbreak confirmed in two districts as health ministry deploys teams", d=long_d)])
        self.assertEqual(len(fx.texts), 2); self.assertGreater(len(fx.texts[0]), 280); self.assertLessEqual(len(fx.texts[1]), 280)
        self.assertEqual(len(out["posted"]), 1)
    def test_dry_run_without_creds(self):
        env = {k: v for k, v in self.env.items() if not k.startswith("X_")}
        W.poll_once(requests=FakeX(), env=env, now=NOW - 3600, items=[])
        fx = FakeX()
        out = W.poll_once(requests=fx, env=env, now=NOW, items=[item(1, r=6)])
        self.assertEqual(len(out["dry"]), 1); self.assertEqual(fx.calls, [])
    def test_status_never_holds_secrets(self):
        self.seed(); W.poll_once(requests=FakeX(), env=self.env, now=NOW, items=[item(1, r=6)])
        blob = json.dumps(W.status())
        for v in ("test-key", '"k"', '"ts"'): self.assertNotIn(v, blob)



class AlertCopy(unittest.TestCase):
    """Matt t458u: tight NWS alert posts, new tagline, no office-city tags."""

    def nws(self, **kw):
        it = item(
            1, k="hazard", r=7, loc="Jasper, TX; Tyler, TX",
            h="Severe Thunderstorm Warning issued 8:11 PM CST until 9:00 PM CST by NWS Lake Charles LA",
            s="A severe thunderstorm warning is active for Jasper and Tyler in Texas until 9:00 PM CST. "
              "The alert was issued at 8:11 PM CST and covers both cities through the next hour. "
              "Residents should prepare for dangerous conditions that could develop quickly.",
            tg=["#Jasper", "#Texas", "#USA", "#LakeCharles", "#SevereWeather", "#NWS", "#WeatherAlert"],
        )
        it.update(kw)
        return it

    def test_tight_copy_new_tagline_and_location_tags(self):
        t, how = W.compose(self.nws(), W.cfg({"WIRE_X_AI": "0"}), W.new_state())
        self.assertIsNotNone(t)
        self.assertEqual(how, "template")
        self.assertTrue(t.startswith("\u26A0") or t.startswith("\u26A0\uFE0F") or "\u26A0" in t[:4], t)
        self.assertIn("SEVERE THUNDERSTORM WARNING", t)
        self.assertIn("Jasper", t)
        self.assertIn("Tyler", t)
        self.assertIn("until 9:00 PM CST", t)
        self.assertNotIn("issued at 8:11", t.lower())
        self.assertNotIn("covers both cities", t.lower())
        self.assertNotIn("residents should prepare", t.lower())
        self.assertNotIn("dangerous conditions", t.lower())
        self.assertTrue(t.endswith(SIGN), t)
        self.assertEqual(SIGN, "Live updates at blackout.network")
        self.assertLessEqual(W.x_len(t), 280)
        self.assertTrue(W.text_ok(t, 280), t)
        self.assertFalse(W.has_link(t), t)
        self.assertIn("#Tyler", t)
        self.assertIn("#Jasper", t)
        self.assertIn("#Texas", t)
        self.assertNotIn("#LakeCharles", t)
        self.assertNotIn("hail", t.lower())
        self.assertNotIn("damaging winds", t.lower())
        # headline + at most two body sentences (plus tags + signoff)
        body = t.split("\n\n")[1] if "\n\n" in t else t
        self.assertLessEqual(len([s for s in body.split(".") if s.strip()]), 2, t)

    def test_includes_wind_and_hail_only_when_in_the_alert(self):
        it = self.nws(s="NWS: 60 mph winds and quarter size hail possible until 9:00 PM CST.")
        t, _ = W.compose(it, W.cfg({"WIRE_X_AI": "0"}), W.new_state())
        self.assertIn("60 mph", t, t)
        self.assertRegex(t.lower(), r"quarter[\s-]?size hail")

    def test_tornado_and_flood_use_matching_emoji(self):
        tornado = self.nws(h="Tornado Warning issued 8:11 PM CST until 9:00 PM CST by NWS Memphis TN",
                           loc="Tunica, MS", s="A tornado warning is in effect until 9:00 PM CST.")
        t, _ = W.compose(tornado, W.cfg({"WIRE_X_AI": "0"}), W.new_state())
        self.assertTrue(t.startswith("\U0001F32A"), t)
        self.assertIn("TORNADO WARNING", t)
        flood = self.nws(h="Flash Flood Warning issued 7:00 PM EST until 10:00 PM EST by NWS Melbourne FL",
                         loc="Sanford, FL", k="weather", s="A flash flood warning is in effect.")
        t, _ = W.compose(flood, W.cfg({"WIRE_X_AI": "0"}), W.new_state())
        self.assertTrue(t.startswith("\U0001F30A"), t)
        self.assertIn("until 10:00 PM EST", t)
        self.assertNotIn("#Melbourne", t)
        self.assertNotIn("#Australia", t)

    def test_non_alert_news_keeps_substance_and_new_signoff(self):
        it = item(1, k="conflict", r=6,
                  h="Over 700 killed, 51 villages destroyed in three months in Taraba region",
                  s="Residents fled across the border after three months of attacks. Aid groups counted 51 villages destroyed. Officials confirmed 700 deaths.")
        t, how = W.compose(it, W.cfg({"WIRE_X_AI": "0"}), W.new_state())
        self.assertIsNotNone(t)
        self.assertTrue(t.startswith("CONFLICT UPDATE"), t)
        self.assertFalse(t.startswith("\u26A0"), t)
        self.assertIn("700", t)
        self.assertTrue(t.endswith(SIGN), t)
        self.assertTrue(W.text_ok(t, 600), t)
        self.assertFalse(W.has_link(t), t)
        # longer write-up may keep more than two sentences of substance
        body = t.split("\n\n")[1] if "\n\n" in t else ""
        self.assertTrue(len(body) > 40, t)

    def test_space_weather_news_is_not_a_tight_nws_alert(self):
        it = item(13, k="space", r=6,
                  h="Geomagnetic storm watch issued as coronal mass ejection heads toward Earth",
                  s="A coronal mass ejection is heading toward Earth and may disturb radio and power systems.")
        self.assertFalse(W.is_official_alert(it))
        t, how = W.compose(it, W.cfg({"WIRE_X_AI": "0"}), W.new_state())
        self.assertIsNotNone(t)
        self.assertTrue(t.startswith("SPACE WEATHER ALERT"), t)
        self.assertFalse(t.startswith("\u26A0"), t)

    def test_signoff_domain_is_not_a_body_link(self):
        good = W.assemble("HEALTH ALERT \u2014 Uganda", "Officials confirmed 12 cases.",
                          ["#Uganda", "#Africa", "#Ebola", "#Outbreak", "#Health"])
        self.assertTrue(good.endswith(SIGN))
        self.assertFalse(W.has_link(good))
        self.assertTrue(W.has_link("Read more at blackout.network today"))
        self.assertFalse(W.has_link(W.sanitize("blackout.network has it")))


if __name__ == "__main__":
    unittest.main()
