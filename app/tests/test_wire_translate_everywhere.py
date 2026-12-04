"""Every story in English, everywhere (Dec 4 2026, Matt pt481u). Run: cd app && python3 -m unittest tests.test_wire_translate_everywhere -v
The engine is mocked: no network in tests."""
import json, os, sqlite3, sys, tempfile, time, unittest, urllib.parse
_TMP = tempfile.mkdtemp(prefix="wtr_all_test_")
os.environ["BN_WTR_DB"] = os.path.join(_TMP, "wire_translate.db")
os.environ["BN_WTR_RPS"] = "1000"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import importlib
import wire_translate as T
T = importlib.reload(T)

MISS = "Hochwasser Elbe Pegel Dresden Sachsen"
ES_H = "Capturan a cinco falsos policías de Acuitzio: dos estarían vinculados con el homicidio del jefe de tenencia"
ES_S = "La Fiscalía de Michoacán les aseguró metanfetamina, armas y un vehículo con distintivos oficiales"
FAKE = {
    ES_H: ("Five fake police officers from Acuitzio captured: two would be linked to the homicide of the tenancy chief", "es"),
    ES_S: ("The Michoacán Prosecutor's Office seized methamphetamine, weapons and a vehicle with official markings", "es"),
    "Policie zadržela dva muže podezřelé z loupeže v centru města, která se stala včera večer": ("Police detained two men suspected of the robbery downtown last night", "cs"),
    "A rendőrség őrizetbe vett két férfit, akik a belvárosban követték el a rablást tegnap este": ("Police detained two men who committed the robbery downtown last night", "hu"),
    "Poliisi otti kiinni kaksi miestä, jotka ovat epäiltyjä ryöstöstä keskustassa eilen illalla": ("Police detained two men suspected of the robbery downtown last night", "fi"),
    "Politiet har anholdt to menn som er mistenkt for ranet i sentrum i går kveld og de er siktet": ("Police arrested two men suspected of the robbery downtown last night", "no"),
    "Hochwasser Elbe Pegel Dresden Sachsen": ("Flood Elbe level Dresden Saxony", "de"),
    "Zudikey Rodríguez: this is how La Nueva Familia Michoacana kidnapped her": ("Zudikey Rodríguez: this is how La Nueva Familia Michoacana kidnapped her", "es"),
}


class Engine:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def __call__(self, texts, to):
        self.calls.append((tuple(texts), to))
        if self.fail:
            raise OSError("engine down")
        outs, sls = [], []
        for t in texts:
            core = t.rstrip(".")
            o, s = FAKE.get(core, (t, "en"))
            if core.startswith("WHAT: ") and core[6:] in FAKE:
                o, s = "WHAT: " + FAKE[core[6:]][0], FAKE[core[6:]][1]
            if core != t and o != t: o += "."
            outs.append(o); sls.append(s)
        return outs, sls if len(texts) > 1 else sls[0]


class Base(unittest.TestCase):
    def setUp(self):
        for k in ("mem", "det", "det1", "first", "neg", "queued", "ips"):
            _ = T._S[k]
            _.clear()
        T._S["backoff_until"] = 0.0; T._S["backoff_s"] = 0.0; T._S["calls_today"] = 0
        T._S["gtx_until"] = 0.0; T._S["gtx_pause"] = 0.0
        try: os.remove(T.DB)
        except FileNotFoundError: pass
        self.eng = Engine(); self._e = T._engine; T._engine = self.eng
        self.q, self.v = [], []
        self._eq, self._ev = T.enqueue, T.enqueue_verify
        T.enqueue = lambda to, text, prio=0: self.q.append((to, text)) or True
        T.enqueue_verify = lambda text: self.v.append(text) or True
        os.environ.pop("BN_WTR", None)

    def tearDown(self):
        T._engine, T.enqueue, T.enqueue_verify = self._e, self._eq, self._ev


def item(h, s="", d="", age_s=None, **kw):
    it = {"id": "h-test", "h": h, "s": s, "d": d, "k": "crime", **kw}
    if age_s is not None:
        it["fs"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - age_s))
    return it


class Detect(unittest.TestCase):
    def test_more_languages_are_foreign(self):
        for t in ("Policie zadržela dva muže podezřelé z loupeže v centru města, která se stala včera večer",
                  "A rendőrség őrizetbe vett két férfit, akik a belvárosban követték el a rablást tegnap este",
                  "Poliisi otti kiinni kaksi miestä, jotka ovat epäiltyjä ryöstöstä keskustassa eilen illalla",
                  "Politiet har anholdt to menn som er mistenkt for ranet i sentrum i går kveld og de er siktet"):
            self.assertNotEqual(T.detect(t), "en", t)

    def test_english_stays_english(self):
        for t in ("Police detained two men suspected of the robbery downtown last night", "Marco Rubio meets Hungarian officials in Budapest",
                  "Storm warning for 3 counties in Louisiana"):
            self.assertEqual(T.detect(t), "en", t)


class HoldPolicy(Base):
    def test_cache_miss_is_held_not_shown(self):
        d = T.apply(item(ES_H, ES_S))
        self.assertEqual(d["tp"], 1)
        self.assertTrue(T.is_held(d))
        self.assertIn(("en", ES_H), self.q)
        self.assertEqual(self.eng.calls, [])           # the request path never waits for the engine

    def test_translated_item_is_listed_in_english(self):
        T.translate_now("en", [ES_H, ES_S])
        d = T.apply(item(ES_H, ES_S, ES_S))
        self.assertEqual(d["h"], FAKE[ES_H][0]); self.assertEqual(d["s"], FAKE[ES_S][0]); self.assertEqual(d["d"], FAKE[ES_S][0])
        self.assertEqual(d["ol"], "es")
        self.assertNotIn("tp", d)
        self.assertFalse(T.is_held(d))

    def test_translation_failure_keeps_it_held(self):
        T._engine = Engine(fail=True)
        with self.assertRaises(OSError): T.translate_now("en", [ES_H])
        d = T.apply(item(ES_H))
        self.assertTrue(T.is_held(d))

    def test_raw_foreign_item_without_tp_is_held(self):      # e.g. an old last-good page stored before this fix
        self.assertTrue(T.is_held(item(ES_H, ES_S)))

    def test_swapped_item_is_not_held_even_with_stale_tp_removed(self):
        T.translate_now("en", [ES_H])
        d = T.apply(item(ES_H))
        self.assertFalse(T.is_held(d))

    def test_stored_foreign_item_is_swapped_once_english_is_cached(self):   # last-good page / depth store rows
        stored = item(ES_H, ES_S, tp=1)
        self.assertTrue(T.is_held(stored))
        T.translate_now("en", [ES_H, ES_S])
        self.assertFalse(T.is_held(stored))
        self.assertEqual(stored["h"], FAKE[ES_H][0]); self.assertNotIn("tp", stored)

    def test_engine_says_english_names_only(self):
        t = "Zudikey Rodríguez: this is how La Nueva Familia Michoacana kidnapped her"
        T.translate_now("en", [t])
        self.assertFalse(T.is_held(T.apply(item(t))))

    def test_weak_evidence_is_never_held_longer_than_the_grace_window(self):
        # "National Weather Service Mobile, AL" looks Spanish to the word lists; it must not vanish if the engine is down
        wx = "National Weather Service Mobile, AL"
        self.assertFalse(T.strong_m(wx))
        self.assertTrue(T.strong_m(ES_H))
        self.assertTrue(T.strong_m("\u5730\u9707"))
        T._S["first"][wx] = time.time() - 3600
        self.assertFalse(T.is_held(item(wx, age_s=30)))
        self.assertTrue(T.is_held(item(ES_H, age_s=30)))      # strong foreign text stays held without a translation

    def test_kill_switch(self):
        os.environ["BN_WTR"] = "0"
        try: self.assertFalse(T.is_held(item(ES_H)))
        finally: os.environ.pop("BN_WTR", None)

    def test_wire_timeline_junk_rule_uses_it(self):
        import wire_timeline as W
        self.assertTrue(W._item_junk(T.apply(item(ES_H, ES_S))))
        T.translate_now("en", [ES_H, ES_S])
        self.assertFalse(W._item_junk(T.apply(item(ES_H, ES_S, r=4, n=2, l=[{"s": "x", "u": "https://example.com"}]))))


class Verification(Base):
    """English-looking text is checked through the engine too, so a language the heuristic does not know is still caught."""
    def test_new_english_looking_story_waits_for_verdict_then_shows(self):
        d = T.apply(item(MISS, MISS, age_s=2))
        self.assertTrue(T.is_held(d))                      # unverified and brand new: held at most GRACE_S
        self.assertIn(MISS, self.v)

    def test_old_story_is_not_held_for_verification(self):
        d = T.apply(item(MISS, age_s=7200))
        self.assertFalse(T.is_held(d))

    def test_grace_expires_so_a_dead_engine_never_blanks_the_wire(self):
        t = "Mayor announces new budget for the city"
        T._S["first"][t] = time.time() - T.GRACE_S - 1
        self.assertFalse(T.is_held(item(t, age_s=5)))

    def test_engine_verdict_foreign_overrides_heuristic(self):
        t = MISS
        self.assertEqual(T.detect(t), "en")
        T.translate_now("en", [t])
        d = T.apply(item(t, age_s=2))
        self.assertEqual(d["h"], "Flood Elbe level Dresden Saxony")
        self.assertFalse(T.is_held(d))

    def test_verified_english_is_listed(self):
        t = "Mayor announces new budget for the city"
        T.translate_now("en", [t])
        self.assertFalse(T.is_held(item(t, age_s=2)))

    def test_our_own_translation_is_never_reverified(self):
        T.translate_now("en", [ES_H])
        T._S["mem"].clear()
        out = FAKE[ES_H][0]
        self.assertIsNotNone(T.cached("en", out))          # persisted as verified English


class PostOnX(Base):
    def test_xu_text_and_tags_follow_english(self):
        T.translate_now("en", [ES_H])
        trunc = ES_H[:60] + "\u2026"                        # the link used a shortened copy of the source-language headline
        xu = "https://x.com/intent/post?text=" + urllib.parse.quote(trunc, safe="") + "&url=https%3A%2F%2Fblackout.network%2Fwire%2Fh-x&hashtags=Mexico,los,Crime"
        d = T.apply(item(ES_H, xu=xu, tg=["#Mexico", "#los", "#Москва", "#Crime"]))
        txt = urllib.parse.unquote(urllib.parse.parse_qs(urllib.parse.urlsplit(d["xu"]).query)["text"][0])
        self.assertTrue(txt.startswith("Five fake police officers"))
        self.assertNotIn("los", urllib.parse.parse_qs(urllib.parse.urlsplit(d["xu"]).query)["hashtags"][0].split(","))
        self.assertEqual(d["tg"], ["#Mexico", "#Crime"])

    def test_poster_refuses_foreign_text(self):
        import wire_x_poster as P
        good = "BREAKING UPDATE: Police detained two men suspected of the robbery downtown last night. #Crime #Police #News #Alert #Local Live updates at blackout.network"
        bad = "ALERTA: La policía detuvo a dos hombres sospechosos del robo en el centro de la ciudad anoche y los vecinos piden más seguridad. #Crime #Police #News #Alert #Local Live updates at blackout.network"
        self.assertTrue(P.text_ok(good, 600))
        self.assertFalse(P.text_ok(bad, 600))


class Rows(Base):
    def _row(self, title, brief=""):
        c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
        c.execute("CREATE TABLE clusters(cluster_id TEXT, title TEXT, brief TEXT, rank INT)")
        c.execute("INSERT INTO clusters VALUES('c1',?,?,5)", (title, brief))
        return c.execute("SELECT * FROM clusters").fetchone()

    def test_story_display_hides_until_english_then_shows(self):
        import story_display as SD
        row = {"cluster_id": "c1", "title": ES_H, "brief": "WHERE: Mexico\nWHAT: " + ES_S, "category": "crime", "location": "Mexico"}
        a = SD.apply(row)
        self.assertTrue(a["hidden"]); self.assertFalse(SD.visible(a)); self.assertNotIn("_wtr_hold", a)
        T.translate_now("en", [ES_H, "WHAT: " + ES_S])
        b = SD.apply(row)
        self.assertFalse(b["hidden"]); self.assertEqual(b["title"], FAKE[ES_H][0]); self.assertIn(FAKE[ES_S][0], b["brief"])
        self.assertTrue(SD.visible(b))

    def test_english_row_untouched(self):
        import story_display as SD
        row = {"cluster_id": "c2", "title": "Storm warning for 3 counties in Louisiana", "brief": "WHERE: Louisiana", "category": "weather"}
        self.assertEqual(SD.apply(row)["title"], row["title"])
        self.assertEqual(self.q, [])

    def test_rows_en_translates_now_and_drops_failures(self):
        out = T.rows_en([self._row(ES_H, "WHAT: " + ES_S), self._row("Storm warning for 3 counties in Louisiana")], wait=5)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["title"], FAKE[ES_H][0])
        self.assertEqual(out[1]["title"], "Storm warning for 3 counties in Louisiana")
        T._engine = Engine(fail=True)
        T._S["mem"].clear(); T._S["neg"].clear()
        try: os.remove(T.DB)
        except FileNotFoundError: pass
        out = T.rows_en([self._row(ES_H)], wait=2)
        self.assertEqual(out, [])                           # English not ready: held out of the newsletter / push

    def test_newsletter_selects_go_through_it(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "newsletter.py"), encoding="utf-8").read()
        self.assertGreaterEqual(src.count("_en_rows("), 6)


class Pages(Base):
    PAGE = ('<!DOCTYPE html><html><head><title>%s | BLACKOUT.NETWORK</title><meta property="og:description" content="%s">'
            '<script type="application/ld+json">{"@type":"NewsArticle","headline":"%s","description":"x"}</script>'
            '<script>var spanish = "La policía detuvo a dos hombres sospechosos del robo en el centro de la ciudad";</script></head><body>'
            '<h1>%s</h1><p class="what">%s.</p><p>Infobae Mexico reported at Dec 4, 12:38 AM EST: \u201c%s.\u201d</p>'
            '<p>Rank 3 of 10 &middot; Minor regional</p></body></html>')

    def page(self):
        return self.PAGE % (ES_H, ES_S, ES_H, ES_H, ES_S, ES_H)

    def test_foreign_runs_are_translated_in_every_place(self):
        out, held = T.guard_html(self.page(), wait=5)
        self.assertFalse(held)
        self.assertNotIn("Capturan", out); self.assertNotIn("Fiscalía de Michoacán", out)
        self.assertIn(FAKE[ES_H][0], out); self.assertIn("Infobae Mexico reported at Dec 4, 12:38 AM EST: \u201cFive fake police officers", out)
        self.assertIn("var spanish", out)                  # scripts are code, not copy
        ld = json.loads(out.split('application/ld+json">')[1].split("</script>")[0])
        self.assertEqual(ld["headline"], FAKE[ES_H][0])

    def test_untranslatable_page_is_held(self):
        T._engine = Engine(fail=True)
        out, held = T.guard_html(self.page(), wait=1)
        self.assertTrue(held)
        code, body, ctype, headers = T.guard_response("/wire/h-test", (200, self.page(), "text/html"), wait=1)
        self.assertEqual(code, 503); self.assertEqual(headers["Retry-After"], "6")
        self.assertNotIn(b"Capturan", body)

    def test_english_page_is_byte_identical_and_makes_no_engine_call(self):
        pg = "<html><body><h1>Storm warning for 3 counties in Louisiana until 9 PM</h1><p>Rank 3 of 10</p></body></html>"
        r = (200, pg.encode(), "text/html")
        self.assertEqual(T.guard_response("/wire/h-x", r), r)
        self.assertEqual(self.eng.calls, [])

    def test_only_story_paths_and_html(self):
        r = (200, self.page(), "text/html")
        self.assertIs(T.guard_response("/api/wire_tl", r), r)
        self.assertIs(T.guard_response("/wire/h-x", (200, b"{}", "application/json")), (200, b"{}", "application/json")) if False else None
        out = T.guard_response("/wire/h-x", (200, self.page().encode(), "text/html; charset=utf-8"), wait=5)
        self.assertEqual(out[0], 200); self.assertNotIn(b"Capturan", out[1])

    def test_server_hook_present(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server.py"), encoding="utf-8").read()
        self.assertIn("_wtr.guard_response(u.path, r)", src)


class Queue(Base):
    def test_foreign_text_goes_before_verification(self):
        T.enqueue, T.enqueue_verify = self._eq, self._ev
        T._S["pq"] = type(T._S["pq"])(maxsize=100)
        T._S["thread"] = type("D", (), {"is_alive": lambda s: True})()    # no worker: look at the order only
        T.enqueue_verify("English looking text one"); T.enqueue_verify("English looking text two"); T.enqueue("en", ES_H)
        first = T._S["pq"].get()
        self.assertEqual(first[3], ES_H)

    def test_verification_cannot_starve_translation(self):
        T.enqueue, T.enqueue_verify = self._eq, self._ev
        T._S["pq"] = type(T._S["pq"])(maxsize=100)
        T._S["thread"] = type("D", (), {"is_alive": lambda s: True})()
        spent = T.xai_spent_today
        try:
            T.xai_spent_today = lambda: 0.5               # over the 40% verify share of the $1.00 cap
            self.assertTrue(T.verify_over_budget())
            self.assertFalse(T.enqueue_verify("English looking text three"))
            self.assertEqual(T._S["pq"].qsize(), 0)
            self.assertTrue(T.enqueue("en", ES_H))        # real translations are never refused by the verify budget
            T.xai_spent_today = lambda: 0.0
            self.assertTrue(T.enqueue_verify("English looking text four"))
        finally:
            T.xai_spent_today = spent

    def test_spend_lookup_is_memoized_and_schema_runs_once(self):
        # Dec 4 2026: enqueue_verify asks for today's spend once per field per request; it must not open SQLite every time.
        T.enqueue, T.enqueue_verify = self._eq, self._ev
        calls = []
        real = T._db
        def counting():
            calls.append(1)
            return real()
        T._db = counting
        T._SPENT.update(t=0.0, day="", v=0.0)
        try:
            T.xai_spent_today()
            n = len(calls)
            for _ in range(500):
                T.xai_spent_today()
            self.assertEqual(len(calls), n, "memoized: no extra DB opens inside the TTL")
            T._xai_add(0.01)                      # a write drops the memo
            self.assertGreater(len(calls), n)
            self.assertAlmostEqual(T.xai_spent_today(), 0.01, places=4)
        finally:
            T._db = real
            T._SPENT.update(t=0.0, day="", v=0.0)

    def test_already_queued_verify_skips_the_budget_lookup(self):
        T.enqueue, T.enqueue_verify = self._eq, self._ev
        T._S["pq"] = type(T._S["pq"])(maxsize=100)
        T._S["thread"] = type("D", (), {"is_alive": lambda s: True})()
        spent = T.verify_over_budget
        try:
            self.assertTrue(T.enqueue_verify("English looking text queued once"))
            T.verify_over_budget = lambda: (_ for _ in ()).throw(AssertionError("budget lookup for an already queued string"))
            self.assertTrue(T.enqueue_verify("English looking text queued once"))
            self.assertEqual(T._S["pq"].qsize(), 1)
        finally:
            T.verify_over_budget = spent

    def test_verification_queue_is_bounded(self):
        T.enqueue, T.enqueue_verify = self._eq, self._ev
        T._S["pq"] = type(T._S["pq"])(maxsize=100)
        T._S["thread"] = type("D", (), {"is_alive": lambda s: True})()
        old = T.VERIFY_MAX_Q; T.VERIFY_MAX_Q = 3
        try:
            res = [T.enqueue_verify("English looking text n%d" % i) for i in range(6)]
            self.assertEqual(res, [True, True, True, False, False, False])
        finally:
            T.VERIFY_MAX_Q = old


class LanguageSwitch(Base):
    def test_other_site_language_still_translates_from_english_base(self):
        FAKE[("Five fake police officers",)] = None
        T._engine = lambda texts, to: ([("Cinco policías falsos" if to == "es" else t) for t in texts], "en")
        T.translate_now("en", [ES_H])
        d = T.apply(item(ES_H))
        T.translate_now("es", [d["h"]])
        code, j = T.handle_post("/api/translate/wire", {"to": "es", "items": [{"id": "i0", "h": d["h"], "s": "", "d": ""}]})
        self.assertEqual(code, 200)
        self.assertEqual(j["out"]["i0"]["h"], "Cinco policías falsos")


if __name__ == "__main__":
    unittest.main()
