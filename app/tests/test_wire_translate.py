"""Wire story auto-translation (Dec 2 2026, Matt t295u). Run: cd app && python3 -m unittest tests.test_wire_translate -v
The engine is mocked: no network in tests."""
import os, sys, tempfile, time, unittest, urllib.parse
_TMP = tempfile.mkdtemp(prefix="wtr_test_")
os.environ["BN_WTR_DB"] = os.path.join(_TMP, "wire_translate.db")
os.environ["BN_WTR_RPS"] = "1000"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import importlib
import wire_translate as T
T = importlib.reload(T)
APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()

FAKE = {   # (text, target) -> (translation, detected source language)
    ("Tiroteo en el centro de Ciudad de Guatemala deja cinco muertos y cinco heridos", "en"): ("Shooting in downtown Guatemala City leaves five dead and five injured", "es"),
    ("Los bomberos atendieron la emergencia en la zona 1.", "en"): ("Firefighters responded to the emergency in zone 1.", "es"),
    ("Взрыв на складе в Подмосковье", "en"): ("Explosion at a warehouse in the Moscow region", "ru"),
    ("Взрыв на складе в Подмосковье", "fr"): ("Explosion dans un entrepôt de la région de Moscou", "ru"),
    ("Earthquake shakes southern Mexico", "fr"): ("Un séisme secoue le sud du Mexique", "en"),
    ("Earthquake shakes southern Mexico", "es"): ("Un sismo sacude el sur de México", "en"),
    ("Authorities assess damage in Oaxaca.", "fr"): ("Les autorités évaluent les dégâts à Oaxaca.", "en"),
    ("Tiroteo en el centro de Ciudad de Guatemala deja cinco muertos y cinco heridos", "de"): ("Schießerei in der Innenstadt von Guatemala-Stadt: fünf Tote und fünf Verletzte", "es"),
    ("Le gouvernement annonce un couvre-feu après les violences", "en"): ("The government announces a curfew after the violence", "fr"),
}


class Engine:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def __call__(self, texts, to):
        self.calls.append((tuple(texts), to))
        if self.fail:
            raise OSError("engine down")
        outs, sl = [], ""
        for t in texts:
            o, s = FAKE.get((t, to), (t, "en"))
            outs.append(o); sl = sl or s
        return outs, sl


class Base(unittest.TestCase):
    def setUp(self):
        T._S["mem"].clear(); T._S["det"].clear(); T._S["queued"].clear(); T._S["ips"].clear()
        T._S["backoff_until"] = 0.0; T._S["backoff_s"] = 0.0; T._S["calls_today"] = 0
        T._S["gtx_until"] = 0.0; T._S["gtx_pause"] = 0.0
        try: os.remove(T.DB)
        except FileNotFoundError: pass
        self.eng = Engine(); self._orig_engine = T._engine; T._engine = self.eng
        self.queued = []; self._orig_enqueue = T.enqueue
        T.enqueue = lambda to, text: self.queued.append((to, text)) or True

    def tearDown(self):
        T._engine = self._orig_engine; T.enqueue = self._orig_enqueue


class Detect(unittest.TestCase):
    def test_non_latin_scripts(self):
        cases = {"Взрыв на складе в Подмосковье": "ru", "انفجار في مستودع بالقرب من موسكو": "ar", "פיצוץ במחסן ליד מוסקבה": "iw",
                 "Έκρηξη σε αποθήκη κοντά στη Μόσχα": "el", "莫斯科附近仓库发生爆炸": "zh-CN", "モスクワ近郊の倉庫で爆発": "ja",
                 "모스크바 인근 창고에서 폭발": "ko", "เกิดระเบิดที่โกดังใกล้มอสโก": "th", "मास्को के पास गोदाम में विस्फोट": "hi", "地震": "zh-CN"}
        for text, code in cases.items():
            self.assertEqual(T.detect(text), code, text)

    def test_latin_languages(self):
        for text in ("Tiroteo en el centro de Ciudad de Guatemala deja cinco muertos y cinco heridos",
                     "Le gouvernement annonce un couvre-feu après les violences dans la capitale",
                     "Die Regierung kündigt nach den Unruhen eine Ausgangssperre für die Stadt an",
                     "Governo autoriza 100 mil contos para quartel de bombeiros e prevê 120 casas em 2027",
                     "Il governo annuncia il coprifuoco dopo gli scontri nella città",
                     "Hükümet şiddet olaylarının ardından sokağa çıkma yasağı ilan etti ve bir açıklama yaptı",
                     "Globálne uvedenie inovatívnych produktov spoločnosti Huawei sa uskutoční 10. decembra"):
            self.assertNotEqual(T.detect(text), "en", text)

    def test_english_stays_english(self):
        for text in ("Israel strikes Gaza as ceasefire talks stall", "M 4.6 - 51 km NW of Isangel, Vanuatu",
                     "Medellín Substation Fire Cuts Power Downtown", "São Paulo police arrest two after bank robbery",
                     "Romania seeks German troops as US considers further military cuts in Europe", "", "OK",
                     "M 4.6 - Vanuatu Magnitude 4.6 earthquake, Vanuatu, depth 157.1 km. Source: EMSC (European-Mediterranean Seismological Centre)."):
            self.assertEqual(T.detect(text), "en", text)

    def test_lang_codes(self):
        self.assertEqual(T.norm_lang("fr"), "fr")
        self.assertEqual(T.norm_lang("zh"), "zh-CN")
        self.assertEqual(T.norm_lang("he"), "iw")
        self.assertEqual(T.norm_lang("pt-BR"), "pt")
        self.assertIsNone(T.norm_lang("xx"))
        self.assertIsNone(T.norm_lang("<script>"))
        import re
        with open(os.path.join(APP, "translate_static", "app.js"), encoding="utf-8") as f:
            picker = set(re.findall(r'\["([a-zA-Z-]+)","[^"]+","[^"]+"\]', f.read()))
        self.assertEqual(picker | {"en"}, T.LANGSET)         # every language in the site-wide picker, nothing else


class ServerEnglish(Base):
    ITEM = {"id": "h-abc", "h": "Tiroteo en el centro de Ciudad de Guatemala deja cinco muertos y cinco heridos",
            "s": "Los bomberos atendieron la emergencia en la zona 1.", "d": "", "k": "crime",
            "xu": "https://x.com/intent/post?text=" + urllib.parse.quote("Tiroteo en el centro de Ciudad de Guatemala deja cinco muertos y cinco heridos", safe="") + "&url=x"}

    def test_miss_never_blocks_and_queues(self):
        d = T.apply(dict(self.ITEM))
        self.assertEqual(d["h"], self.ITEM["h"])          # served as-is
        self.assertEqual(d["tp"], 1)
        self.assertEqual(d["o"]["h"], self.ITEM["h"])
        self.assertIn(("en", self.ITEM["h"]), self.queued)
        self.assertEqual(self.eng.calls, [])                # no engine call on the request path

    def test_non_english_feed_to_english_default(self):
        T.translate_now("en", [self.ITEM["h"], self.ITEM["s"]])
        d = T.apply(dict(self.ITEM))
        self.assertEqual(d["h"], "Shooting in downtown Guatemala City leaves five dead and five injured")
        self.assertEqual(d["s"], "Firefighters responded to the emergency in zone 1.")
        self.assertEqual(d["ol"], "es")
        self.assertEqual(d["o"]["h"], self.ITEM["h"])
        self.assertNotIn("tp", d)
        self.assertIn(urllib.parse.quote(d["h"], safe=""), d["xu"])   # Post on X text follows the English headline

    def test_english_item_untouched(self):
        it = {"id": "x1", "h": "Earthquake shakes southern Mexico", "s": "Authorities assess damage in Oaxaca.", "d": ""}
        d = T.apply(dict(it))
        self.assertEqual(d, it)
        self.assertEqual(self.queued, [])

    def test_cache_hit_is_instant_and_persistent(self):
        T.translate_now("en", ["Взрыв на складе в Подмосковье"])
        n = len(self.eng.calls)
        T._S["mem"].clear()                                   # sqlite survives a restart
        d = T.apply({"id": "r1", "h": "Взрыв на складе в Подмосковье", "s": "", "d": ""})
        self.assertEqual(d["h"], "Explosion at a warehouse in the Moscow region")
        self.assertEqual(len(self.eng.calls), n)
        t0 = time.time()
        for _ in range(2000): T.apply({"id": "r1", "h": "Взрыв на складе в Подмосковье", "s": "", "d": ""})
        self.assertLess(time.time() - t0, 2.0)

    def test_engine_says_already_english(self):
        txt = "Ransomware claim: netrunner lists GEG Telecomunicazioni via RansomLook recent ransomware claims"
        out = T.translate_now("en", [txt])
        self.assertEqual(out[0][0], txt)
        self.assertEqual(T.apply({"id": "e", "h": txt, "s": "", "d": ""})["h"], txt)

    def test_kill_switch(self):
        os.environ["BN_WTR"] = "0"
        try:
            d = T.apply(dict(self.ITEM))
            self.assertEqual(d, self.ITEM)
            self.assertEqual(T.handle_post("/api/translate/wire", {"to": "fr", "items": [{"id": "a", "h": "x"}]})[1].get("off"), 1)
        finally:
            del os.environ["BN_WTR"]


class VisitorLanguage(Base):
    def test_english_story_to_french(self):
        code, j = T.handle_post("/api/translate/wire", {"to": "fr", "items": [{"id": "i0", "h": "Earthquake shakes southern Mexico", "s": "Authorities assess damage in Oaxaca.", "d": ""}]})
        self.assertEqual(code, 200)
        self.assertEqual(j["pending"], ["i0"])               # first ask: queued, answered on the next poll
        T.translate_now("fr", ["Earthquake shakes southern Mexico", "Authorities assess damage in Oaxaca."])
        code, j = T.handle_post("/api/translate/wire", {"to": "fr", "items": [{"id": "i0", "h": "Earthquake shakes southern Mexico", "s": "Authorities assess damage in Oaxaca.", "d": ""}]})
        self.assertEqual(j["out"]["i0"]["h"], "Un séisme secoue le sud du Mexique")
        self.assertEqual(j["out"]["i0"]["s"], "Les autorités évaluent les dégâts à Oaxaca.")
        self.assertEqual(j["pending"], [])

    def test_non_english_story_to_another_language(self):
        T.translate_now("fr", ["Взрыв на складе в Подмосковье"])
        T.translate_now("de", ["Tiroteo en el centro de Ciudad de Guatemala deja cinco muertos y cinco heridos"])
        out, pend, br = T.translate_items("fr", [{"id": "a", "h": "Взрыв на складе в Подмосковье"}])
        self.assertEqual(out["a"]["h"], "Explosion dans un entrepôt de la région de Moscou")
        self.assertEqual(out["a"]["ol"], "ru")
        out, pend, br = T.translate_items("de", [{"id": "b", "h": "Tiroteo en el centro de Ciudad de Guatemala deja cinco muertos y cinco heridos"}])
        self.assertTrue(out["b"]["h"].startswith("Schießerei"))

    def test_picker_codes_accepted(self):
        T.translate_now("es", ["Earthquake shakes southern Mexico"])
        code, j = T.handle_post("/api/translate/wire", {"to": "es", "items": [{"id": "z", "h": "Earthquake shakes southern Mexico"}]})
        self.assertEqual(j["out"]["z"]["h"], "Un sismo sacude el sur de México")
        self.assertEqual(T.handle_post("/api/translate/wire", {"to": "zh", "items": [{"id": "z", "h": "x"}]})[1]["to"], "zh-CN")

    def test_bad_requests(self):
        self.assertEqual(T.handle_post("/api/translate/wire", {"to": "xx", "items": [{"id": "a", "h": "b"}]})[0], 400)
        self.assertEqual(T.handle_post("/api/translate/wire", {"to": "fr", "items": []})[0], 400)
        self.assertEqual(T.handle_post("/api/translate/wire", {"to": "fr"})[0], 400)
        self.assertEqual(T.handle_post("/api/translate/nope", {})[0], 404)

    def test_per_ip_rate_limit(self):
        many = [{"id": f"i{i}", "h": f"Story number {i} " + "x" * 10, "s": f"Summary {i}", "d": f"Detail {i}"} for i in range(60)]
        old = T.IP_BUDGET; T.IP_BUDGET = (100, 300)
        try:
            self.assertEqual(T.handle_post("/api/translate/wire", {"to": "fr", "items": many}, ip="1.2.3.4")[0], 429)
            self.assertEqual(T.handle_post("/api/translate/wire", {"to": "fr", "items": many[:10]}, ip="5.6.7.8")[0], 200)
        finally:
            T.IP_BUDGET = old


class Fallback(Base):
    def test_engine_down_worker_backs_off_and_wire_still_serves(self):
        T._engine = Engine(fail=True)
        T.enqueue = self._orig_enqueue
        T._S["thread"] = None
        txt = "Le gouvernement annonce un couvre-feu après les violences"
        self.assertTrue(T.enqueue("en", txt))
        for _ in range(100):
            if T._S["backoff_s"] > 0: break
            time.sleep(0.02)
        self.assertGreater(T._S["backoff_s"], 0)              # circuit breaker engaged
        self.assertIn("OSError", T._S["last_error"] or "")
        d = T.apply({"id": "f", "h": txt, "s": "", "d": ""})  # never raises, original text shown
        self.assertEqual(d["h"], txt)
        self.assertEqual(d["tp"], 1)

    def test_retry_after_recovery(self):
        T._engine = Engine(fail=True)
        txt = "Le gouvernement annonce un couvre-feu après les violences"
        with self.assertRaises(OSError):
            T.translate_now("en", [txt])
        self.assertIsNone(T.cached("en", txt))              # failures are never cached
        T._engine = self.eng
        self.assertEqual(T.translate_now("en", [txt])[0][0], "The government announces a curfew after the violence")

    def test_segment_mismatch_falls_back_to_single_calls(self):
        calls = []
        def eng(texts, to):
            calls.append(len(texts))
            if len(texts) > 1: raise ValueError("segment mismatch")
            return [FAKE.get((texts[0], to), (texts[0], "en"))[0]], "es"
        T._engine = eng
        out = T.translate_now("en", ["Tiroteo en el centro de Ciudad de Guatemala deja cinco muertos y cinco heridos", "Los bomberos atendieron la emergencia en la zona 1."])
        self.assertEqual(out[1][0], "Firefighters responded to the emergency in zone 1.")
        self.assertIn(1, calls)

    def test_apply_never_raises_on_odd_input(self):
        self.assertIsNone(T.apply(None))
        self.assertEqual(T.apply({"id": "q", "h": None, "s": 5, "d": ["x"]})["id"], "q")


class EngineChain(Base):
    """Google first; on 429/403 its breaker opens and English falls back to xAI (capped); other languages go to the browser."""
    def setUp(self):
        super().setUp()
        T._engine = self._orig_engine
        self.g, self.x = [], []
        self._g, self._x = T._engine_gtx, T._engine_xai
        os.environ["XAI_API_KEY"] = os.environ.get("XAI_API_KEY") or "test-key-not-real"
        self._had_key = "XAI_API_KEY" in os.environ

    def tearDown(self):
        T._engine_gtx, T._engine_xai = self._g, self._x
        super().tearDown()

    def refuse(self, texts, to):
        import urllib.error
        self.g.append(texts)
        raise urllib.error.HTTPError("https://translate.googleapis.com", 429, "Too Many Requests", {}, None)

    def xai(self, texts, to):
        self.x.append((tuple(texts), to))
        return [FAKE.get((t, to), (t, "en"))[0] for t in texts], [FAKE.get((t, to), (t, "en"))[1] for t in texts]

    def test_google_refused_english_falls_back_to_xai(self):
        T._engine_gtx, T._engine_xai = self.refuse, self.xai
        txt = "Le gouvernement annonce un couvre-feu après les violences"
        out = T.translate_now("en", [txt, "Взрыв на складе в Подмосковье"])
        self.assertEqual(out[0], ("The government announces a curfew after the violence", "fr"))
        self.assertEqual(out[1], ("Explosion at a warehouse in the Moscow region", "ru"))
        self.assertFalse(T.gtx_ok())                         # breaker open: no more Google calls for a while
        self.assertEqual(len(self.g), 1)
        self.assertEqual(len(self.x), 2)                     # the refused string, then the rest batched
        T.translate_now("en", ["Le gouvernement annonce un couvre-feu après les violences", "Los bomberos atendieron la emergencia en la zona 1.",
                               "Tiroteo en el centro de Ciudad de Guatemala deja cinco muertos y cinco heridos"])
        self.assertEqual(len(self.x), 3)                     # breaker open: one xAI batch for both new strings, no Google call
        self.assertEqual(len(self.g), 1)

    def test_google_never_gets_a_mixed_batch(self):
        sizes = []
        T._engine_gtx = lambda texts, to: (sizes.append(len(texts)) or ([FAKE.get((t, to), (t, "en"))[0] for t in texts], FAKE.get((texts[0], to), (texts[0], "en"))[1]))
        T.translate_now("en", ["Le gouvernement annonce un couvre-feu après les violences", "Взрыв на складе в Подмосковье",
                               "Earthquake shakes southern Mexico"])
        self.assertEqual(sizes, [1, 1, 1])                   # one source language per request
        self.assertEqual(T.cached("en", "Взрыв на складе в Подмосковье")[0], "Explosion at a warehouse in the Moscow region")

    def test_other_language_goes_to_browser_when_google_refused(self):
        T._S["gtx_until"] = time.time() + 600
        code, j = T.handle_post("/api/translate/wire", {"to": "fr", "items": [{"id": "a", "h": "Earthquake shakes southern Mexico"}]})
        self.assertEqual(code, 200)
        self.assertEqual(j.get("browser"), 1)
        self.assertEqual(self.queued, [])                    # nothing queued, no paid engine for visitor languages

    def test_xai_never_used_for_other_languages(self):
        T._engine_gtx, T._engine_xai = self.refuse, self.xai
        with self.assertRaises(T.EngineUnavailable):
            T.translate_now("fr", ["Earthquake shakes southern Mexico"])
        self.assertEqual(self.x, [])

    def test_xai_daily_cap(self):
        T._S["gtx_until"] = time.time() + 600
        T._engine_xai = self.xai
        os.environ["BN_WTR_XAI_DAILY_USD"] = "0.01"
        try:
            T._xai_add(0.02)
            self.assertFalse(T.xai_ok("en"))
            with self.assertRaises(T.EngineUnavailable):
                T.translate_now("en", ["Le gouvernement annonce un couvre-feu après les violences"])
            self.assertEqual(self.x, [])
        finally:
            del os.environ["BN_WTR_XAI_DAILY_USD"]

    def test_xai_kill_switch(self):
        os.environ["BN_WTR_XAI"] = "0"
        try:
            self.assertFalse(T.xai_ok("en"))
        finally:
            del os.environ["BN_WTR_XAI"]

    def test_non_english_target_unavailable_does_not_back_off_english(self):
        T._S["gtx_until"] = time.time() + 600
        T.enqueue = self._orig_enqueue
        T._S["thread"] = None
        T.enqueue("fr", "Earthquake shakes southern Mexico")
        for _ in range(50):
            if not T._S["queued"]: break
            time.sleep(0.02)
        self.assertEqual(T._S["backoff_s"], 0.0)


class Wiring(unittest.TestCase):
    def test_route_and_owned_db(self):
        import addons, render_rules
        hit = next(n for p, n in addons.ROUTES.items() if "/api/translate/wire".startswith(p))
        self.assertEqual(hit, "wire_translate")
        self.assertIn("wire_translate.db", render_rules.RENDER_OWNED)

    def test_wire_serializer_wrapped(self):
        src = _read(os.path.join(APP, "wire_timeline.py"))
        self.assertIn("_item_untranslated = _item", src)
        self.assertIn('<script src="/api/translate/app.js" defer></script>', src)
        self.assertIn("data-bntr-foot", src)

    def test_client_translates_live(self):
        js = _read(os.path.join(APP, "wire_timeline_static", "app.js"))
        self.assertIn("/api/translate/wire", js)
        self.assertIn('"bn:lang"', js)
        self.assertIn('e.key==="bn_lang"', js)
        tj = _read(os.path.join(APP, "translate_static", "app.js"))
        self.assertIn('new CustomEvent("bn:lang"', tj)

    def test_post_body_fits(self):
        # the server truncates request bodies; a cut-off JSON body became a 400 and dropped the batch
        srv = _read(os.path.join(APP, "server.py"))
        self.assertIn('64000 if self.path.startswith("/api/translate/wire")', srv)
        js = _read(os.path.join(APP, "wire_timeline_static", "app.js"))
        self.assertIn("sz+n>30000", js)
        self.assertIn("if(!r.ok)throw r.status", js)


if __name__ == "__main__":
    unittest.main()
