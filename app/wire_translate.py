"""Wire story auto-translation (Dec 2 2026, Matt t295u).

"All feeds that come in new stories into the wire ... need to match whatever the language that was chosen. Everything translates into
the appropriate language based on the global settings that each user has chosen."

Two layers, one cache:
  1. Server, English base. Every Wire item that wire_timeline._item() serializes (/api/wire_tl, the pool, the SSR first page, the
     realtime stream, hub items) passes through apply(). A story whose headline / summary / dek is not English (non-Latin script, or
     Latin text that reads as Spanish, French, German, Portuguese, Italian, Turkish, ...) is shown in English from the cache, with the
     original kept in "o" and the source language in "ol". A cache miss never blocks the request: the item is served as-is with
     "tp": 1 and queued for the background translator; the next poll (or the browser, see 2) gets the English text.
  2. Browser, visitor language. /wire reads the global site language (localStorage / cookie "bn_lang", set by the site-wide picker in
     /api/translate/app.js). For any language other than English it POSTs the stories on the page to /api/translate/wire and swaps in
     the translated text (cache hits answer at once, misses are polled). Switching the picker re-translates the list live.

Engines (server only, never a visitor's or Matt's connection):
  1. Google's public translate endpoint (translate.googleapis.com, client=gtx, sl=auto): free, every language. Throttled
     (BN_WTR_RPS, default 4/s), daily cap (BN_WTR_DAILY, 40000 calls). An HTTP 429/403 opens its own breaker (30 min, doubling to 6 h):
     Render's shared egress IPs are often refused (seen live Dec 2 2026 4:36 AM ET).
  2. xAI (XAI_API_KEY, BN_WTR_MODEL default grok-4.20-0309-non-reasoning), ONLY for the English base (target "en"; non-English stories
     are a few percent of the feed), batched 12 strings per call, hard daily cap BN_WTR_XAI_DAILY_USD (default 1.00, ET day; spend kept
     in wire_translate.db). BN_WTR_XAI=0 turns it off.
  For any other target language with Google refused, /api/translate/wire answers {"browser": 1} at once and the /wire page lets the
  site-wide Google page translator translate the (already English) stories in the visitor's browser, as on every other page.
When every engine is down the original text is shown; nothing on /wire ever waits on it.

Cache: wire_translate.db (sqlite, Render-owned so it survives deploys; render_rules.RENDER_OWNED), key = sha1(target + text), plus an
in-memory LRU. Every distinct string is translated once per language, ever.

Env: BN_WTR=0 kill switch (apply() and the endpoint become no-ops), BN_WTR_DB, BN_WTR_RPS, BN_WTR_DAILY, BN_WTR_URL.
Never touches scanner.py, scoring, push.py, jets.py, config.json or blackout.db.
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import queue
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("BN_WTR_DB") or os.path.join(BASE, "wire_translate.db")
URL = os.environ.get("BN_WTR_URL", "https://translate.googleapis.com/translate_a/single")
RPS = max(0.2, float(os.environ.get("BN_WTR_RPS", "4")))
DAILY = int(os.environ.get("BN_WTR_DAILY", "40000"))
MAX_FIELD = 1200          # chars per field sent to the engine
MAX_POST_ITEMS = 60
IP_BUDGET = (2500, 300)   # per IP: at most 2500 uncached fields queued per 5 min
UA = "Mozilla/5.0 (compatible; blackout.network wire translator)"
XAI_API = (os.environ.get("BN_WTR_XAI_API") or "https://api.x.ai/v1").rstrip("/")
XAI_MODEL = (os.environ.get("BN_WTR_MODEL") or "grok-4.20-0309-non-reasoning").strip()


def _fenv(k, d):
    try:
        return float(os.environ.get(k) or d)
    except (TypeError, ValueError):
        return d

# Site-wide picker codes (translate_static/app.js, Google codes) plus the old picker's aliases.
LANGS = ("af sq am ar hy az eu be bn bs bg my ca ceb zh-CN zh-TW hr cs da nl en eo et tl fi fr gl ka de el gu ht ha iw hi hmn hu is ig id "
         "ga it ja jw kn kk km rw ko ku ky lo la lv lt mk mg ms ml mt mi mr mn ne no ps fa pl pt pa ro ru sm sr sn sd si sk sl so es su sw "
         "sv tg ta te th tr uk ur uz vi cy xh yi yo zu").split()
LANGSET = set(LANGS)
ALIAS = {"zh": "zh-CN", "zt": "zh-TW", "pb": "pt", "nb": "no", "he": "iw", "jv": "jw", "fil": "tl", "zh-cn": "zh-CN", "zh-tw": "zh-TW"}


def norm_lang(code):
    c = str(code or "").strip()
    c = ALIAS.get(c, ALIAS.get(c.lower(), c))
    if c in LANGSET:
        return c
    base = c.split("-")[0].lower()
    base = ALIAS.get(base, base)
    return base if base in LANGSET else None


def _same(a, b):
    """Engine language codes vs picker codes (he/iw, jv/jw, zh-CN/zh)."""
    if not a or not b:
        return False
    a, b = (ALIAS.get(a, a).split("-")[0].lower(), ALIAS.get(b, b).split("-")[0].lower())
    a, b = ALIAS.get(a, a), ALIAS.get(b, b)
    return a == b


# ------------------------------------------------------------------ language detection (cheap, no model)
_NONLATIN = re.compile(
    "[\u0370-\u03ff\u0400-\u052f\u0530-\u058f\u0590-\u05ff\u0600-\u06ff\u0700-\u08ff\u0900-\u0dff\u0e00-\u0eff\u0f00-\u0fff"
    "\u1000-\u109f\u10a0-\u10ff\u1100-\u11ff\u1780-\u17ff\u3040-\u30ff\u3100-\u312f\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\ufb1d-\ufdff\ufe70-\ufeff]")
_LETTER = re.compile(r"[^\W\d_]", re.U)
_WORD = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)?", re.U)
_URL = re.compile(r"https?://\S+|www\.\S+|\S+@\S+")
_DIAC = re.compile("[\u00c0-\u00ff\u0100-\u024f\u1e00-\u1eff]")
_EN = set("""the of and to in is was for on that with by from at as are be has have had this it its an will said says after over
new not but were been who which their more than about into up out two three could would should may can after before during
against amid near amid police killed dead dies people year years day week official officials report reports says told warns
government state city county storm fire attack strike crash man woman men women children chief minister president what when
how why where they we you he she his her our your all no yes just also first last other some any most such these those under
between while because until since without within among across around through off down back only still again
earthquake magnitude depth source via million billion data breach affects claim claims lists recent jobs targets alert warning
flood floods quake rain snow wind power outage""".split())
# Function words that are not English words (so "die", "on", "in", "a", "son", "per" etc. are left out on purpose).
_FW = {
    "es": "el los las del al una unos unas por para con sin sobre entre según tras hasta desde muy más también pero porque cuando como "
          "está están fue fueron será ser hay tiene tienen sus este esta estos estas ese esa dijo afirmó años muertos heridos gobierno "
          "presidente ciudad contra durante ante aunque donde qué quien ya le lo se y en de que un la".split(),
    "pt": "os das dos uma umas pelo pela pelos pelas com sem sobre entre após até desde muito mais também mas porque quando como "
          "está estão foi foram será ser há tem têm seus suas este esta estes estas esse essa disse anos mortos feridos governo cidade "
          "contra durante não são ao à às num numa da do na no em e de que um".split(),
    "fr": "le les des du au aux une un est sont été être avec sans pour par sur dans entre après avant depuis très plus aussi mais "
          "parce quand comme cette ces ses leur leurs selon contre pendant ont fait dit ans morts blessés gouvernement ville qui que "
          "ne pas il elle ils elles nous vous et de la".split(),
    "de": "der das den dem des ein eine einen einem einer und ist sind war waren wird werden nicht mit von zu für auf bei nach aus "
          "über unter gegen ohne um durch auch aber oder wenn dass sich hat haben noch nur schon sehr mehr jahr jahre tote verletzte "
          "regierung stadt im zum zur vom beim".split(),
    "it": "il lo gli della dello degli delle dei del nella nel nei negli sulla sul con senza per tra fra dopo prima molto più anche ma "
          "perché quando come questa questo questi queste sono stato stata essere hanno anni morti feriti governo città contro "
          "durante che non una uno e di la le".split(),
    "nl": "het een van en is zijn werd worden niet met voor op bij naar uit over onder tegen zonder door ook maar als dat zich heeft "
          "hebben nog alleen al zeer meer jaar doden gewonden regering stad de".split(),
    "tr": "ve bir bu da de ile için olarak olan oldu daha çok gibi kadar sonra önce ama ancak şu ise değil var yok yıl öldü yaralı "
          "hükümet kent şehir".split(),
    "id": "dan yang di ke dari untuk dengan pada adalah ini itu akan tidak juga oleh dalam sebagai karena atau saat setelah sudah "
          "telah bisa ada orang tahun tewas pemerintah kota".split(),
    "pl": "się nie jest są był była było przez dla oraz jak jego jej ich także który która które po przy pod nad bez od do na w z "
          "lat zginął rząd miasto".split(),
    "sv": "och att det som för med inte till av på är var har den ett en om efter vid från också men eller när sig år döda".split(),
    "ro": "și în la cu pentru din pe care este sunt fost după despre mai dar sau când acest această ani morți guvernul".split(),
    "vi": "của và các có là được trong cho với những người một này đã không khi theo năm".split(),
    "cs": "je jsou byl byla bylo byli být pro jako ale nebo také však již který která které při podle jeho její jejich "
          "není tento tato tyto aby když policie vláda".split(),
    "hu": "az egy hogy nem van volt meg már még vagy mint ezt azt után között ellen szerint rendőrség kormány".split(),
    "fi": "ja on ei että oli mutta ovat kun tai myös jo vain sekä joka ole mitä jos poliisi hallitus".split(),
    "da": "og er ikke det som til af på for med har var fra efter også eller når politiet regeringen".split(),
    "no": "og er ikke det som til av på for med har var fra etter også eller når politiet regjeringen".split(),
    "hr": "je su da se na za od koji koja koje nije bio bila bilo također ali ili policija vlada".split(),
}
_FWS = {k: set(v) for k, v in _FW.items()}
_ALLFW = set().union(*_FWS.values()) - _EN


def detect(text):
    """'en' when the text reads as English (or has too little to judge), else a best-guess language code (the engine re-detects)."""
    t = _URL.sub(" ", text or "")
    letters = _LETTER.findall(t)
    if len(letters) < 2:
        return "en"
    nl = len(_NONLATIN.findall(t))
    if nl >= 2 and nl >= 0.25 * len(letters):
        for rx, code in ((r"[\u3040-\u30ff]", "ja"), (r"[\uac00-\ud7af\u1100-\u11ff]", "ko"), (r"[\u3400-\u9fff]", "zh-CN"),
                         (r"[\u0400-\u052f]", "ru"), (r"[\u0600-\u06ff\u0750-\u08ff\ufb50-\ufdff\ufe70-\ufeff]", "ar"),
                         (r"[\u0590-\u05ff\ufb1d-\ufb4f]", "iw"), (r"[\u0370-\u03ff]", "el"), (r"[\u0e00-\u0e7f]", "th"),
                         (r"[\u0900-\u097f]", "hi"), (r"[\u0980-\u09ff]", "bn")):
            if re.search(rx, t):
                return code
        return "auto"
    words = [w.lower() for w in _WORD.findall(t)]
    if not words:
        return "en"
    en = sum(1 for w in words if w in _EN)
    best, bscore = None, 0
    for code, fw in _FWS.items():
        s = sum(1 for w in words if w in fw and w not in _EN)
        if s > bscore:
            best, bscore = code, s
    diac = sum(1 for w in words if _DIAC.search(w))
    n = len(words)
    # Latin text: foreign when its non-English function words clearly outnumber English ones.
    if bscore >= 2 and bscore >= en * 1.5 + 1:
        return best
    if bscore >= 1 and en == 0 and (diac >= 1 or n <= 6):
        return best
    if en == 0 and diac >= 2 and diac >= 0.25 * n:
        return "auto"
    if n >= 6 and en <= 0.08 * n and diac >= 0.15 * n:
        return "auto"
    if n >= 8 and en <= 0.05 * n:
        return "auto"      # long text with almost no English function words: let the engine decide (cached either way)
    return "en"


# ------------------------------------------------------------------ cache
_S = getattr(sys, "_bn_wtr_state", None)
if _S is None:
    _S = sys._bn_wtr_state = {"mem": collections.OrderedDict(), "lock": threading.Lock(), "q": queue.Queue(maxsize=6000),
                              "queued": set(), "thread": None, "ips": {}, "day": "", "calls_today": 0, "calls": 0, "hits": 0,
                              "misses": 0, "errors": 0, "last_error": None, "backoff_until": 0.0, "backoff_s": 0.0,
                              "last_call": 0.0, "det": collections.OrderedDict(), "same": 0,
                              "gtx_until": 0.0, "gtx_pause": 0.0, "gtx_ok": 0, "gtx_err": 0, "xai_calls": 0, "xai_err": 0}
# Dec 4 2026 (site stability): the depth mirror walks 30k live + 60k archive rows (3 text fields each) through is_held() on every full pass; caps of
# 20-40k thrashed every memo below, so each pass (and every request sharing them) re-ran the heuristics and opened SQLite per unknown string.
# Sized for the full mirror (about 250 MB worst case on the 4 GB web node). BN_WTR_CAP_SCALE=1 restores 20k-40k-sized memos.
_CAPX = max(1, int(os.environ.get("BN_WTR_CAP_SCALE", "8") or 8))
MEM_MAX = 40000 * (_CAPX // 2 or 1)
DET_MAX = 20000 * _CAPX
KEY_MAX = 30000 * _CAPX      # the "neg" and "first" memos
for _k, _v in (("pq", None), ("seq", 0), ("first", None), ("neg", None), ("det1", None), ("pool", None), ("held_n", 0),
               ("verified", 0), ("verify_q", 0)):
    if _k not in _S:
        _S[_k] = (queue.PriorityQueue(maxsize=8000) if _k == "pq" else
                  collections.OrderedDict() if _k in ("first", "neg", "det1") else _v)
GRACE_S = float(os.environ.get("BN_WTR_GRACE_S", "20"))      # a brand-new, English-looking story waits at most this long for the engine's language verdict
RECENT_S = float(os.environ.get("BN_WTR_RECENT_S", "600"))   # ... and only stories first seen this recently wait at all (a restart never blanks the Wire)


def on():
    return os.environ.get("BN_WTR", "1") != "0"


def _key(to, text):
    return hashlib.sha1((to + "\x00" + text).encode("utf-8")).hexdigest()


_DB_READY = set()    # Dec 4 2026 (site stability): the journal-mode PRAGMA and both CREATE TABLEs run once per DB file, not on every call


def _db():
    ready = DB in _DB_READY and os.path.exists(DB)
    c = sqlite3.connect(DB, timeout=5)
    if not ready:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("CREATE TABLE IF NOT EXISTS tr (k TEXT PRIMARY KEY, lang TEXT, src_lang TEXT, src TEXT, out TEXT, created REAL)")
        c.execute("CREATE TABLE IF NOT EXISTS spend (day TEXT PRIMARY KEY, usd REAL, calls INTEGER)")
        _DB_READY.add(DB)
    return c


def _mem_put(k, v):
    m = _S["mem"]
    m[k] = v
    m.move_to_end(k)
    while len(m) > MEM_MAX:
        m.popitem(last=False)


def cached(to, text):
    """(out, src_lang) or None. Memory first, then sqlite. Never calls the engine."""
    if not text:
        return (text, "")
    k = _key(to, text)
    v = _S["mem"].get(k)
    if v is not None:
        return v
    try:
        c = _db()
        try:
            r = c.execute("SELECT out, src_lang FROM tr WHERE k=?", (k,)).fetchone()
        finally:
            c.close()
    except sqlite3.Error:
        r = None
    if r:
        v = (r[0], r[1] or "")
        _mem_put(k, v)
        return v
    return None


def _store(to, pairs):
    """pairs: [(src_text, out_text, src_lang)]"""
    rows = []
    for s, o, sl in pairs:
        k = _key(to, s)
        _mem_put(k, (o, sl))
        rows.append((k, to, sl, s[:4000], o[:4000], time.time()))
        if to == "en" and o and o != s and not _same(sl, "en"):
            k2 = _key(to, o)          # the English we just made is English: never verify it again
            _mem_put(k2, (o, "en"))
            rows.append((k2, to, "en", o[:4000], o[:4000], time.time()))
    try:
        c = _db()
        try:
            c.executemany("INSERT OR REPLACE INTO tr VALUES(?,?,?,?,?,?)", rows)
            c.commit()
        finally:
            c.close()
    except sqlite3.Error as ex:
        _S["last_error"] = f"db: {ex}"[:200]


# ------------------------------------------------------------------ engines
class EngineUnavailable(RuntimeError):
    pass


def gtx_ok():
    return time.time() >= _S["gtx_until"]


def _gtx_refused():
    _S["gtx_err"] += 1
    _S["gtx_pause"] = min(6 * 3600.0, max(1800.0, _S["gtx_pause"] * 2))
    _S["gtx_until"] = time.time() + _S["gtx_pause"]


def xai_on():
    return os.environ.get("BN_WTR_XAI", "1") != "0" and bool((os.environ.get("XAI_API_KEY") or "").strip())


def _et_day():
    try:
        from zoneinfo import ZoneInfo
        from datetime import datetime
        return datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    except Exception:
        return time.strftime("%Y-%m-%d")


_SPENT = {"t": 0.0, "day": "", "v": 0.0}
SPENT_TTL_S = float(os.environ.get("BN_WTR_SPENT_TTL_S", "15"))


def xai_spent_today():
    """Today's xAI spend. Dec 4 2026 (site stability): memoized for SPENT_TTL_S seconds. enqueue_verify() asks this for every English-looking
    field of every item on every /wire, /api/wire_tl and map request (thousands of calls each, one SQLite connect + 3 statements per call):
    those calls were the top request-thread stacks in cpu_prof and made /wire answer in 30-70 s. BN_WTR_SPENT_TTL_S=0 restores a read per call."""
    day = _et_day()
    now = time.time()
    if SPENT_TTL_S > 0 and _SPENT["day"] == day and now - _SPENT["t"] < SPENT_TTL_S:
        return _SPENT["v"]
    try:
        c = _db()
        try:
            r = c.execute("SELECT usd FROM spend WHERE day=?", (day,)).fetchone()
        finally:
            c.close()
        v = float(r[0]) if r else 0.0
    except sqlite3.Error:
        return _SPENT["v"] if _SPENT["day"] == day else 0.0
    _SPENT.update(t=now, day=day, v=v)
    return v


def _xai_add(usd):
    try:
        c = _db()
        try:
            c.execute("INSERT INTO spend VALUES(?,?,1) ON CONFLICT(day) DO UPDATE SET usd=usd+excluded.usd, calls=calls+1", (_et_day(), usd))
            c.commit()
            _SPENT["t"] = 0.0     # next xai_spent_today() re-reads the table
        finally:
            c.close()
    except sqlite3.Error:
        pass


def xai_ok(to):
    return to == "en" and xai_on() and xai_spent_today() < _fenv("BN_WTR_XAI_DAILY_USD", 1.0)


_XAI_PROMPT = ("You translate short news headlines and summaries for a news wire. Translate every string in the JSON array the user "
               "sends into {lang}. Keep the meaning exact; keep names, places, numbers, units, acronyms and quotes; do not add or drop facts; "
               "no commentary. A string already in {lang} is returned unchanged. Answer with ONLY a JSON object: "
               "{{\"out\": [{{\"l\": \"<ISO 639-1 code of that string's source language>\", \"t\": \"<translation>\"}}, ...]}} "
               "with exactly one entry per input string, same order.")


def _engine_xai(texts, to):
    """xAI chat completion for a batch of strings. Returns ([out...], src_lang). Never logs the key or the body."""
    key = (os.environ.get("XAI_API_KEY") or "").strip()
    body = {"model": XAI_MODEL, "temperature": 0, "messages": [
        {"role": "system", "content": _XAI_PROMPT.format(lang="English" if to == "en" else to)},
        {"role": "user", "content": json.dumps([t[:MAX_FIELD] for t in texts], ensure_ascii=False)}]}
    req = urllib.request.Request(XAI_API + "/chat/completions", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + key,
                                          "User-Agent": "blackout-network-wire-translate/1"})
    _S["xai_calls"] += 1
    with urllib.request.urlopen(req, timeout=40) as r:
        d = json.loads(r.read().decode("utf-8", "replace"))
    u = d.get("usage") or {}
    _xai_add(round(int(u.get("prompt_tokens") or 0) * _fenv("BN_WTR_PRICE_IN", 1.25) / 1e6 +
                   int(u.get("completion_tokens") or 0) * _fenv("BN_WTR_PRICE_OUT", 2.50) / 1e6, 6))
    txt = d["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", txt, re.S)
    j = json.loads(m.group(0))
    rows = j.get("out") or []
    if len(rows) != len(texts):
        raise ValueError("segment mismatch")
    outs, sls = [], []
    for x, t in zip(rows, texts):
        if isinstance(x, dict):
            outs.append(str(x.get("t") or "").strip() or t); sls.append(str(x.get("l") or "").strip().lower()[:8])
        else:
            outs.append(str(x).strip() or t); sls.append("")
    return outs, sls


def _engine(texts, to):
    """Engine chain: Google (free) unless its breaker is open, else xAI for English. Returns ([out...], src_lang)."""
    if gtx_ok():
        try:
            r = _engine_gtx(texts, to)
            _S["gtx_ok"] += 1
            return r
        except urllib.error.HTTPError as ex:
            if ex.code in (403, 429, 503):
                _gtx_refused()
            else:
                raise
        except ValueError:
            raise
    if xai_ok(to):
        try:
            return _engine_xai(texts, to)
        except Exception:
            _S["xai_err"] += 1
            raise
    raise EngineUnavailable("no engine for " + to)


def _batch_size():
    # Google detects ONE source language per request (sl=auto), so a request never mixes strings: a mixed batch detected as the
    # target language comes back untranslated. xAI reports a language per string, so it batches.
    return 1 if gtx_ok() else 12


def _engine_gtx(texts, to):
    """One Google call for a few short strings joined by newlines. Returns ([out...], src_lang)."""
    q = "\n".join(t.replace("\n", " ").replace("\r", " ")[:MAX_FIELD] for t in texts)
    u = URL + "?" + urllib.parse.urlencode({"client": "gtx", "sl": "auto", "tl": to, "dt": "t", "q": q})
    req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=12) as r:
        j = json.loads(r.read().decode("utf-8"))
    out = "".join((seg[0] or "") for seg in (j[0] or []) if seg and isinstance(seg[0], str))
    sl = j[2] if len(j) > 2 and isinstance(j[2], str) else ""
    parts = [p.strip() for p in out.split("\n")]
    if len(parts) != len(texts):
        if len(texts) == 1:
            return [out.strip()], sl
        raise ValueError("segment mismatch")
    return parts, sl


def translate_now(to, texts):
    """Synchronous translate with cache (background thread and tests). Returns [(out, src_lang)] in order; raises on engine failure."""
    res, miss = {}, []
    for t in dict.fromkeys(texts):
        v = cached(to, t)
        if v is not None:
            res[t] = v
        else:
            miss.append(t)
    i = 0
    while i < len(miss):
        chunk, size = [], 0
        bs = _batch_size()
        while i < len(miss) and len(chunk) < bs and size + len(miss[i]) < (1800 if bs <= 3 else 6000):
            chunk.append(miss[i]); size += len(miss[i]) + 1; i += 1
        if not chunk:
            chunk = [miss[i]]; i += 1
        _throttle()
        try:
            outs, sl = _engine(chunk, to)
        except ValueError:
            outs, sl = [], []
            for t in chunk:
                _throttle()
                o, s1 = _engine([t], to)
                outs.append(o[0]); sl.append(s1[0] if isinstance(s1, list) else s1)
        pairs = []
        for n, (s, o) in enumerate(zip(chunk, outs)):
            o = o or s
            sl_n = (sl[n] if n < len(sl) else "") if isinstance(sl, list) else sl
            if _same(sl_n, to):
                o = s           # already in the target language: keep the source text exactly
                _S["same"] += 1
            pairs.append((s, o, sl_n))
            res[s] = (o, sl_n)
        _store(to, pairs)
    return [res[t] for t in texts]


def _throttle():
    day = time.strftime("%Y-%m-%d")
    if _S["day"] != day:
        _S["day"], _S["calls_today"] = day, 0
    if _S["calls_today"] >= DAILY:
        raise RuntimeError("daily cap")
    wait = _S["last_call"] + 1.0 / RPS - time.time()
    if wait > 0:
        time.sleep(wait)
    _S["last_call"] = time.time()
    _S["calls_today"] += 1
    _S["calls"] += 1


def _worker():
    """Drains the priority queue in small same-language batches. Priority 0 = text that reads as foreign (translate now),
    priority 1 = language verification of English-looking text (engine verdict only)."""
    while True:
        first = _S["pq"].get()
        batch, later = [(first[2], first[3])], []
        while len(batch) < 12:
            try:
                nxt = _S["pq"].get_nowait()
            except queue.Empty:
                break
            (batch if nxt[2] == first[2] else later).append((nxt[2], nxt[3]) if nxt[2] == first[2] else nxt)
        for x in later:            # other languages go back in line
            try:
                _S["pq"].put_nowait(x)
            except queue.Full:
                _S["queued"].discard((x[2], x[3]))
        to = first[2]
        if first[0] == 1 and verify_over_budget():      # verification-only batch (priority 1) and the verify share is spent
            for x in batch:
                _S["queued"].discard(x)
            continue
        try:
            now = time.time()
            if now < _S["backoff_until"]:
                time.sleep(_S["backoff_until"] - now)
            todo = [t for _, t in batch if cached(to, t) is None]
            if todo:
                translate_now(to, todo)
            _S["backoff_s"] = 0.0
        except EngineUnavailable as ex:
            # nothing can translate into this language right now (Google refused, xAI is English-only or capped): drop it quietly,
            # the browser path or the next serialization asks again; English work is not held up by a backoff
            _S["last_error"] = f"{time.strftime('%H:%M:%S')} {str(ex)[:160]}"
            if to == "en":
                _S["backoff_s"] = min(120.0, max(20.0, _S["backoff_s"] * 2))
                _S["backoff_until"] = time.time() + _S["backoff_s"]
        except Exception as ex:
            _S["errors"] += 1
            _S["last_error"] = f"{time.strftime('%H:%M:%S')} {type(ex).__name__}: {str(ex)[:160]}"
            _S["backoff_s"] = min(120.0, max(5.0, _S["backoff_s"] * 2))
            _S["backoff_until"] = time.time() + _S["backoff_s"]
        finally:
            for x in batch:
                _S["queued"].discard(x)


def _ensure_worker():
    t = _S.get("thread")
    if t is None or not t.is_alive():
        t = threading.Thread(target=_worker, name="bn-wire-translate", daemon=True)
        _S["thread"] = t
        t.start()


def enqueue(to, text, prio=0):
    if not text or not on():
        return False
    key = (to, text)
    if key in _S["queued"]:
        return True
    try:
        _S["seq"] += 1
        _S["pq"].put_nowait((prio, _S["seq"], to, text))
    except queue.Full:
        return False
    _S["queued"].add(key)
    _ensure_worker()
    return True


VERIFY_S = int(float(os.environ.get("BN_WTR_VERIFY_H", "12")) * 3600)     # only stories newer than this are language-verified
VERIFY_MAX_Q = int(os.environ.get("BN_WTR_VERIFY_MAXQ", "1500"))          # verification never piles up behind real translations
VERIFY_SHARE = float(os.environ.get("BN_WTR_VERIFY_SHARE", "0.4"))        # share of the daily xAI budget verification may use


def verify_over_budget():
    try:
        return xai_spent_today() >= VERIFY_SHARE * _fenv("BN_WTR_XAI_DAILY_USD", 1.0)
    except Exception:
        return False


def enqueue_verify(text):
    """Low priority: ask the engine which language an English-looking string is in (verdict is cached in wire_translate.db)."""
    if os.environ.get("BN_WTR_VERIFY", "1") == "0":
        return False
    _S["verify_q"] += 1
    if ("en", text) in _S["queued"]:
        return True        # already waiting for the engine: no budget lookup, no second queue entry (this runs once per field per request)
    if _S["pq"].qsize() >= VERIFY_MAX_Q or verify_over_budget():
        return False       # foreign text keeps the whole budget: translations first, verification only with what is left
    return enqueue("en", text, prio=1)


# ------------------------------------------------------------------ Wire items
FIELDS = ("h", "s", "d")
_UTC = None


def _lru_put(m, k, v, cap):
    m[k] = v
    m.move_to_end(k)
    while len(m) > cap:
        m.popitem(last=False)


def detect_m(t):
    """detect() with a small memo (the same strings are checked on every serialization)."""
    m = _S["det1"]
    v = m.get(t)
    if v is None:
        v = detect(t)
        _lru_put(m, t, v, DET_MAX)
    return v


_TOK = re.compile(r"[^\W_]+", re.U)


def _near(out, t):
    """True when the engine's 'translation' is the same text (names, numbers, already English): nothing to swap."""
    if not out or not t:
        return True
    if out.strip() == t.strip():
        return True
    a, b = set(_TOK.findall(out.lower())), set(_TOK.findall(t.lower()))
    if not a or not b:
        return True
    return len(a & b) / float(len(a | b)) >= 0.8


# Strings the engine has not answered: look in SQLite again after this long (a verdict this process stores goes straight to memory, so a longer
# wait only affects answers written by another process). Was 30 s; BN_WTR_NEG_TTL_S=30 restores it.
_NEG_TTL_S = float(os.environ.get("BN_WTR_NEG_TTL_S", "300") or 30)


def _known(t):
    """(out, src_lang) the engine already gave for this string, else None. Memory first; sqlite at most once per 30 s per unknown string."""
    k = _key("en", t)
    v = _S["mem"].get(k)
    if v is not None:
        return v
    nm, now = _S["neg"], time.time()
    t0 = nm.get(k)
    if t0 is not None and now - t0 < _NEG_TTL_S:
        return None
    v = cached("en", t)
    if v is None:
        _lru_put(nm, k, now, KEY_MAX)
    return v


def _first_age(t):
    m, now = _S["first"], time.time()
    t0 = m.get(t)
    if t0 is None:
        _lru_put(m, t, now, KEY_MAX)
        return 0.0
    return now - t0


_TS_MEMO = collections.OrderedDict()


def _epoch(v):
    e = _TS_MEMO.get(v)
    if e is None:
        from datetime import datetime, timezone
        e = datetime.strptime(v[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        _lru_put(_TS_MEMO, v, e, 5000)
    return e


def _age(d):
    """Seconds since the story was first seen (None when unknown)."""
    try:
        for k in ("fs", "t"):
            v = d.get(k)
            if isinstance(v, str) and len(v) >= 19:
                return max(0.0, time.time() - _epoch(v))
    except Exception:
        pass
    return None


def _field(t, age=None, f="h", verify=True):
    """What to do with one text field -> (state, (english, src_lang)).
    keep = already English; tr = foreign, English is cached; pending = foreign (or not yet verified and brand new): hold it.
    The language of every string is decided by the heuristic first and by the engine's own source-language answer second:
    English-looking h/s of recent stories are verified through the engine too (queued, cached), so a language the heuristic
    does not know is still caught within seconds."""
    h = detect_m(t)
    if h == "en":
        if f == "d" or not verify:
            return "keep", None
        v = _known(t)
        if v is None:
            enqueue_verify(t)
            if age is not None and age < RECENT_S and _first_age(t) < GRACE_S:
                return "pending", None
            return "keep", None
    else:
        v = _known(t)
        if v is None:
            enqueue("en", t)
            if strong_m(t):
                return "pending", None
            # weak evidence only (a state abbreviation or a date can look like a foreign word): wait for the verdict like an
            # unverified English story, but never hold it longer than the grace window
            if verify and age is not None and age < RECENT_S and _first_age(t) < GRACE_S:
                return "pending", None
            return "keep", None
    out, sl = v
    if _same(sl, "en") or _near(out, t):
        return "keep", None
    return "tr", v


_TAG_BAD = None


def _tag_ok(tag):
    t = str(tag or "").lstrip("#").strip()
    if not t or _NONLATIN.search(t):
        return False
    return t.lower() not in _ALLFW


def _fix_xu(d, out_h, orig_h):
    """The Post-on-X link must carry the English headline and English-only tags."""
    xu = d.get("xu")
    if not isinstance(xu, str) or "text=" not in xu:
        return
    if out_h:
        m = re.search(r"([?&]text=)([^&]*)", xu)
        if m:
            cur = urllib.parse.unquote(m.group(2))
            if detect_m(cur) != "en" or (orig_h and cur[:24].lower() == orig_h[:24].lower() and cur != out_h):
                eh = out_h if len(out_h) <= 240 else out_h[:239].rstrip() + "\u2026"
                xu = xu[:m.start(2)] + urllib.parse.quote(eh, safe="") + xu[m.end(2):]
    m = re.search(r"([?&]hashtags=)([^&]*)", xu)
    if m:
        tags = [x for x in urllib.parse.unquote(m.group(2)).split(",") if x]
        keep = [x for x in tags if _tag_ok(x)]
        if len(keep) != len(tags):
            xu = xu[:m.start(2)] + urllib.parse.quote(",".join(keep), safe=",") + xu[m.end(2):]
    d["xu"] = xu


def _fix_tags(d):
    tg = d.get("tg")
    if isinstance(tg, list) and any(not _tag_ok(x) for x in tg):
        d["tg"] = [x for x in tg if _tag_ok(x)]
    _fix_xu(d, "", "")


def apply(d, to="en"):
    """Translate one serialized Wire item in place (cache only; misses are queued, item gets tp=1 and wire_timeline._item_junk holds it
    from every list until the English exists). Language is decided per field (h, s, d). Never raises."""
    try:
        if not on() or not isinstance(d, dict):
            return d
        age = _age(d)
        verify = age is not None and age < VERIFY_S
        orig = {f: d.get(f) or "" for f in FIELDS}
        out, src, pending = {}, "", False
        for f in FIELDS:
            t = orig[f]
            if not t:
                continue
            st, v = _field(t, age, f, verify)
            if st == "keep":
                continue
            if st == "pending":
                pending = True
                _S["misses"] += 1
                continue
            _S["hits"] += 1
            out[f] = v[0]
            src = src or v[1]
        if out:
            d["o"] = orig
            d["ol"] = src or ""
            d.update(out)
            _fix_xu(d, out.get("h", ""), orig.get("h", ""))
        if pending:
            d["tp"] = 1
            if "o" not in d:
                d["o"] = orig
        else:
            d.pop("tp", None)
        _fix_tags(d)
        return d
    except Exception as ex:
        _S["errors"] += 1
        _S["last_error"] = f"apply: {type(ex).__name__}: {str(ex)[:160]}"
        return d


_HELD_MEMO = {}
_HELD_TTL = float(os.environ.get("BN_WTR_HELD_TTL_S", "8") or 0)


def is_held(d):
    """_is_held_raw with an 8 s per-item verdict memo (Dec 4 2026, site stability). The map pins (heat3), the X poster and the Wire list all call this
    once per item per request, each paying detect/_known/SQLite lookups; request threads were still ~50% of the web process CPU. Only "not held" verdicts are kept, and an item the check
    rewrote in place (English swapped in) is never memoized, so a hit can't skip the rewrite. BN_WTR_HELD_TTL_S=0 restores a check on every call."""
    if _HELD_TTL <= 0 or not isinstance(d, dict):
        return _is_held_raw(d)
    try:
        k = (d.get("id"), d.get("h"), d.get("s"), d.get("d"), d.get("tp"), d.get("fs") or d.get("t"))
        now = time.time()
        hit = _HELD_MEMO.get(k)
        if hit is not None and now - hit[0] < _HELD_TTL:
            return hit[1]
    except Exception:
        return _is_held_raw(d)
    v = _is_held_raw(d)
    try:
        if v is False and k == (d.get("id"), d.get("h"), d.get("s"), d.get("d"), d.get("tp"), d.get("fs") or d.get("t")):
            # only "not held" is remembered: a held story must be re-checked at once, the moment its English arrives
            if len(_HELD_MEMO) > 60000:
                _HELD_MEMO.clear()
            _HELD_MEMO[k] = (now, v)
    except Exception:
        pass
    return v


def _is_held_raw(d):
    """True when a serialized Wire item still carries (or may carry) text that is not English, so it must not be listed.
    Policy (Matt, Dec 2-4 2026): if the English is not ready, hold the story rather than show it untranslated.
    An item that is served from a store (last-good page, depth store) and still has source-language text is re-applied first: when
    the English has been cached since, it is swapped in and the item is listed."""
    try:
        if not on() or not isinstance(d, dict):
            return False
        age = _age(d)
        verify = age is not None and age < VERIFY_S
        held = False
        for attempt in (0, 1):
            states = []
            for f in FIELDS:
                t = d.get(f)
                if t and isinstance(t, str):
                    states.append(_field(t, age, f, verify)[0])
            if "pending" in states:
                held = True
                break
            if "tr" in states:
                if attempt == 0:
                    apply(d)
                    continue
                held = True
                break
            held = bool(d.get("tp")) and attempt == 0 and bool(apply(d).get("tp"))
            break
        if held:
            hid = d.get("id")
            if hid:
                _S.setdefault("held_ids", collections.OrderedDict())
                _lru_put(_S["held_ids"], str(hid), time.time(), 2000)
        return held
    except Exception:
        return False


def held_count(window_s=600):
    now = time.time()
    return sum(1 for t in list((_S.get("held_ids") or {}).values()) if now - t < window_s)


def _sync(texts, wait):
    """Translate now (bounded by `wait` seconds). Returns {text: (english, src_lang)} for the strings that finished."""
    res = {}
    texts = list(dict.fromkeys(t for t in texts if t))

    def run():
        try:
            for t, v in zip(texts, translate_now("en", texts)):
                res[t] = v
        except Exception as ex:
            _S["last_error"] = f"sync: {type(ex).__name__}: {str(ex)[:120]}"
    if not texts:
        return res
    th = threading.Thread(target=run, daemon=True, name="bn-wtr-sync")
    th.start()
    th.join(max(0.1, wait))
    return res


def text_en(t, wait=0.0):
    """English for one display string (story pages): cached translation, else the original (and the string is queued). Never raises.
    With wait > 0 the engine is called now, for at most `wait` seconds."""
    try:
        if not on() or not t or detect_m(t) == "en":
            return t
        st, v = _field(t, None, "d", False)
        if st == "keep":
            return t
        if st == "tr":
            return v[0] or t
        if wait > 0:
            r = _sync([t], wait).get(t)
            if r and not (_same(r[1], "en") or _near(r[0], t)):
                return r[0] or t
        return t
    except Exception:
        return t


def row_en(r, pending=None):
    """Cluster row (title, brief) -> English. A row whose English is not ready gets "_wtr_hold" (story_display makes it hidden).
    `pending`: optional list that collects the strings still waiting for the engine."""
    try:
        if not on() or not isinstance(r, dict):
            return r
        hold = False
        for f in ("title", "brief"):
            t = r.get(f)
            if not t or not isinstance(t, str):
                continue
            if f == "brief" and "\n" in t:
                lines, ch = t.split("\n"), False
                for i, ln in enumerate(lines):
                    if len(ln) < 14:
                        continue
                    st, v = _field(ln, None, "d", False)
                    if st == "tr":
                        lines[i], ch = v[0], True
                    elif st == "pending":
                        hold = True
                        if pending is not None:
                            pending.append(ln)
                if ch:
                    r[f] = "\n".join(lines)
                continue
            st, v = _field(t, None, "d", False)
            if st == "tr":
                r[f] = v[0]
            elif st == "pending":
                hold = True
                if pending is not None:
                    pending.append(t)
        if hold:
            r["_wtr_hold"] = True
        return r
    except Exception:
        return r


def _rg(r, k):
    try:
        return r[k] if k in r.keys() else ""
    except Exception:
        return ""


def rows_en(rows, wait=20.0):
    """Cluster rows (sqlite3.Row or dict) for outbound content (newsletters, pushes) -> rows that read in English. English rows come back
    untouched; foreign rows come back as dict copies with English title/brief (translated now, at most `wait` seconds in all); rows whose
    English is not ready in time are dropped (held), never sent in their source language."""
    rows = list(rows)
    if not on():
        return rows

    def conv(r):
        t, b = _rg(r, "title") or "", _rg(r, "brief") or ""
        if detect_m(t) == "en" and not any(len(x) >= 14 and detect_m(x) != "en" for x in b.split("\n")):
            return r, []
        pend = []
        d = row_en(dict(r), pend)
        if d.pop("_wtr_hold", False):
            return None, pend
        return d, []

    try:
        res = [conv(r) for r in rows]
        pend = [t for x, p in res if x is None for t in p]
        if pend and wait > 0:
            _sync(pend, wait)
            res = [conv(r) if x is None else (x, []) for (x, p), r in zip(res, rows)]
        _S["rows_held"] = _S.get("rows_held", 0) + sum(1 for x, _ in res if x is None)
        return [x for x, _ in res if x is not None]
    except Exception as ex:
        _S["errors"] += 1
        _S["last_error"] = f"rows_en: {type(ex).__name__}: {str(ex)[:160]}"
        return rows


# ------------------------------------------------------------------ whole HTML pages (story pages, previews)
_SCRIPT = re.compile(r"(<script\b[^>]*>.*?</script>|<style\b[^>]*>.*?</style>)", re.S | re.I)
_TEXTNODE = re.compile(r">([^<>]{14,})<")
_ATTRS = re.compile(r'(\s(?:alt|title|aria-label|placeholder)=")([^"]{14,})(")|(<meta\b[^>]*?\bcontent=")([^"]{14,})(")', re.I)
_QUOTES = re.compile(r"([\u201c\u00ab\u201e])([^\u201d\u00bb\u201d]{10,})([\u201d\u00bb\u201c])")
_SEPS = re.compile(r"(\s\|\s|\s\u00b7\s)")


def detect_strong(t):
    """Language code only when the evidence is strong (non-Latin script, or non-English function words clearly dominate)."""
    t2 = _URL.sub(" ", t or "")
    words = [w.lower() for w in _WORD.findall(t2)]
    if len(words) < 4:
        return None
    nl = len(_NONLATIN.findall(t2))
    letters = len(_LETTER.findall(t2))
    if nl >= 4 and nl >= 0.4 * max(1, letters):
        return detect(t2)
    en = sum(1 for w in words if w in _EN)
    best, bscore = None, 0
    for code, fw in _FWS.items():
        s = sum(1 for w in words if w in fw and w not in _EN)
        if s > bscore:
            best, bscore = code, s
    if bscore >= 2 and bscore >= en * 1.5 + 1:
        return best
    return None


def strong_m(t):
    """True when the text is clearly not English: a non-Latin script, or non-English function words dominate (see detect_strong)."""
    m = _S["det1"]
    k = "T\x00" + t
    v = m.get(k)
    if v is None:
        t2 = _URL.sub(" ", t or "")
        nl, letters = len(_NONLATIN.findall(t2)), len(_LETTER.findall(t2))
        v = bool((nl >= 2 and nl >= 0.25 * max(1, letters)) or detect_strong(t))
        _lru_put(m, k, v, DET_MAX)
    return v


def detect_strong_m(t):
    m = _S["det1"]
    k = "S\x00" + t
    v = m.get(k, 0)
    if v == 0:
        v = detect_strong(t)
        _lru_put(m, k, v, DET_MAX)
    return v


def _split_runs(t):
    """A text run -> [plain, open-quote, quoted, close-quote, plain, ...] with page-title suffixes ("Headline | BLACKOUT.NETWORK") split
    off, so a Spanish quote inside English wording, or a headline before the site name, is judged on its own."""
    out = []
    for i, q in enumerate(_QUOTES.split(t)):
        if q == "":
            continue
        if i % 4 == 0:
            out.extend(x for x in _SEPS.split(q) if x != "")
        else:
            out.append(q)
    return out


_pieces = _split_runs


_LD_KEYS = ("headline", "description", "name", "alternativeHeadline", "articleBody", "text")


def _walk_ld(x, fn):
    if isinstance(x, dict):
        for k, v in list(x.items()):
            if k in _LD_KEYS and isinstance(v, str):
                x[k] = fn(v)
            else:
                _walk_ld(v, fn)
    elif isinstance(x, list):
        for i, v in enumerate(x):
            if isinstance(v, str):
                continue
            _walk_ld(v, fn)


def _ld_parse(block):
    m = re.match(r"(<script\b[^>]*>)(.*)(</script>)$", block, re.S | re.I)
    if not m:
        return None
    try:
        return m.group(1), json.loads(m.group(2)), m.group(3)
    except Exception:
        return None


def guard_html(body, wait=6.0, stats_out=None):
    """(html, held). Every visible text run, alt/title/aria attribute, meta content and JSON-LD string on a story page that reads as
    non-English is replaced by its English translation (translated now, at most `wait` seconds in all). When a strongly foreign run
    cannot be translated in time, held=True and the caller must not serve the page."""
    import html as _html
    pieces = {}      # unescaped piece -> (state, (english, lang))

    def judge(t):
        t = t.strip()
        if len(t) < 14 or t in pieces or not detect_strong_m(t):
            return      # only runs with strong evidence of another language: dates, place names and meta tags are not sent to the engine
        pieces[t] = _field(t, None, "d", False)

    parts = _SCRIPT.split(body)
    lds = {}
    for i, p in enumerate(parts):
        if i % 2 == 1:
            if "ld+json" in p[:240].lower():
                ld = _ld_parse(p)
                if ld:
                    lds[i] = ld
                    _walk_ld(ld[1], lambda v: (judge(v), v)[1])
            continue
        for m in _TEXTNODE.finditer(p):
            for pc in _pieces(_html.unescape(m.group(1))):
                judge(pc)
        for m in _ATTRS.finditer(p):
            judge(_html.unescape(m.group(2) or m.group(5) or ""))
    todo = [t for t, (st, _) in pieces.items() if st == "pending"]
    if todo and wait > 0:
        for t, r in _sync(todo, wait).items():
            pieces[t] = ("keep", None) if (_same(r[1], "en") or _near(r[0], t)) else ("tr", r)
    held = any(st == "pending" and detect_strong(t) for t, (st, _) in pieces.items())
    if stats_out is not None:
        stats_out.update({"pieces": len(pieces), "swapped": sum(1 for s_, _ in pieces.values() if s_ == "tr"), "held": held})
    if not any(st == "tr" for st, _ in pieces.values()):
        return body, held

    def eng(t):
        pr = pieces.get(t.strip())
        if pr and pr[0] == "tr" and t.strip():
            return t.replace(t.strip(), pr[1][0])
        return t

    def node(m):
        t = _html.unescape(m.group(1))
        new = "".join(eng(pc) for pc in _split_runs(t))
        return m.group(0) if new == t else ">" + _html.escape(new, quote=False) + "<"

    def attr(m):
        if m.group(2) is not None:
            raw, a, z = m.group(2), m.group(1), m.group(3)
        else:
            raw, a, z = m.group(5), m.group(4), m.group(6)
        t = _html.unescape(raw)
        new = "".join(eng(pc) for pc in _split_runs(t))
        return m.group(0) if new == t else a + _html.escape(new, quote=True) + z

    for i, p in enumerate(parts):
        if i % 2 == 0:
            parts[i] = _ATTRS.sub(attr, _TEXTNODE.sub(node, p))
        elif i in lds:
            a, j, z = lds[i]
            _walk_ld(j, eng)
            parts[i] = a + json.dumps(j, ensure_ascii=False).replace("</", "<\\/") + z
    return "".join(parts), held


def held_page(title="Translating this story"):
    """Minimal page for a story whose English is not ready (never the foreign text)."""
    b = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
         '<meta name="robots" content="noindex"><meta http-equiv="refresh" content="6"><title>%s | BLACKOUT.NETWORK</title></head>'
         '<body style="background:#0b0b0c;color:#f2f2f2;font-family:system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;margin:0">'
         '<main style="max-width:30rem;padding:1.5rem;text-align:center"><h1 style="font-size:1.5rem">Translating this story into English</h1>'
         '<p style="color:#b5b5b5">It will appear in a few seconds. This page reloads on its own.</p>'
         '<p><a style="color:#f2f2f2" href="/wire">Back to The Wire</a></p></main></body></html>') % title
    return 503, b.encode("utf-8"), "text/html", {"Retry-After": "6", "Cache-Control": "no-store", "X-Robots-Tag": "noindex"}


STORY_GUARD_PREFIXES = ("/wire/", "/preview/story/")


def guard_response(path, r, wait=6.0):
    """Server hook: story-page responses (HTML) leave in English or not at all. Never raises; returns r unchanged on any problem."""
    try:
        if not on() or not isinstance(r, (list, tuple)) or len(r) < 2 or r[0] != 200:
            return r
        if not any(path.startswith(p) for p in STORY_GUARD_PREFIXES):
            return r
        ctype = (r[2] if len(r) > 2 else "text/html") or ""
        if "html" not in str(ctype):
            return r
        body = r[1]
        raw = body.decode("utf-8", "replace") if isinstance(body, (bytes, bytearray)) else str(body)
        new, held = guard_html(raw, wait=wait)
        if held:
            _S["held_pages"] = _S.get("held_pages", 0) + 1
            return held_page()
        if new == raw:
            return r
        _S["guarded_pages"] = _S.get("guarded_pages", 0) + 1
        nb = new.encode("utf-8") if isinstance(body, (bytes, bytearray)) else new
        return (r[0], nb) + tuple(r[2:])
    except Exception as ex:
        _S["errors"] += 1
        _S["last_error"] = f"guard: {type(ex).__name__}: {str(ex)[:160]}"
        return r


def english_ok(text):
    """For outbound copy (X posts, newsletters, pushes): True only when the text reads as English."""
    try:
        if not on() or not text:
            return True
        for pc in _pieces(str(text)):
            if detect_strong(pc):
                return False
        return detect_m(str(text)) == "en" or not detect_strong(str(text))
    except Exception:
        return True



def translate_items(to, items, ip=None):
    """Browser path: [{id,h,s,d}] -> ({id: {h,s,d,ol}}, [pending ids]). Cache hits answer now; misses are queued."""
    out, pending, new_misses = {}, [], []
    browser = to != "en" and not gtx_ok()     # no free engine right now: the visitor's browser translates (site-wide picker)
    for it in items[:MAX_POST_ITEMS]:
        if not isinstance(it, dict):
            continue
        iid = str(it.get("id") or "")[:64]
        if not iid:
            continue
        r, ok, sl = {}, True, ""
        for f in FIELDS:
            t = str(it.get(f) or "")[:MAX_FIELD].strip()
            if not t:
                r[f] = ""
                continue
            v = cached(to, t)
            if v is None:
                ok = False
                new_misses.append(t)
            else:
                r[f] = v[0]
                sl = sl or v[1]
        if ok:
            r["ol"] = sl
            out[iid] = r
        else:
            pending.append(iid)
    if new_misses and browser:
        return out, pending, True
    if new_misses:
        if ip is not None:
            now = time.time()
            b = [x for x in _S["ips"].get(ip, []) if now - x[0] < IP_BUDGET[1]]
            if sum(n for _, n in b) + len(new_misses) > IP_BUDGET[0]:
                _S["ips"][ip] = b
                raise OverflowError("rate")
            b.append((now, len(new_misses)))
            _S["ips"][ip] = b
            if len(_S["ips"]) > 5000:
                _S["ips"].clear()
        for t in dict.fromkeys(new_misses):
            enqueue(to, t)
    return out, pending, False


def stats():
    try:
        c = _db()
        try:
            per = {l: n for l, n in c.execute("SELECT lang, COUNT(*) FROM tr GROUP BY lang")}
        finally:
            c.close()
    except sqlite3.Error:
        per = {}
    return {"on": on(), "engine": "google-gtx, then xai for English (server side)", "cached": sum(per.values()), "cached_by_lang": per,
            "mem": len(_S["mem"]), "queue": _S["pq"].qsize(), "held_now": held_count(), "verify_enqueued": _S["verify_q"],
            "guarded_pages": _S.get("guarded_pages", 0), "held_pages": _S.get("held_pages", 0), "calls_today": _S["calls_today"], "daily_cap": DAILY,
            "calls": _S["calls"], "hits": _S["hits"], "misses": _S["misses"], "same_lang": _S["same"], "errors": _S["errors"],
            "last_error": _S["last_error"], "backoff_s": _S["backoff_s"],
            "backoff_left_s": max(0, round(_S["backoff_until"] - time.time(), 1)), "langs": len(LANGS),
            "google": {"ok": gtx_ok(), "calls_ok": _S["gtx_ok"], "refused": _S["gtx_err"],
                       "paused_left_s": max(0, round(_S["gtx_until"] - time.time()))},
            "xai": {"on": xai_on(), "model": XAI_MODEL, "calls": _S["xai_calls"], "errors": _S["xai_err"],
                    "spent_today_usd": round(xai_spent_today(), 4), "daily_cap_usd": _fenv("BN_WTR_XAI_DAILY_USD", 1.0)}}


def handle_get(path, qs):
    if path == "/api/translate/wire/stats":
        return 200, stats()
    if path == "/api/translate/wire/langs":
        return 200, {"langs": LANGS, "default": "en"}
    return 404, {"error": "not found"}


def handle_post(path, data, ip=None):
    if path != "/api/translate/wire":
        return 404, {"error": "not found"}
    if not on():
        return 200, {"to": "en", "out": {}, "pending": [], "off": 1}
    if not isinstance(data, dict):
        return 400, {"error": "bad request"}
    to = norm_lang(data.get("to"))
    if not to:
        return 400, {"error": "unsupported language"}
    items = data.get("items")
    if not isinstance(items, list) or not items:
        return 400, {"error": f"items must be a list of 1-{MAX_POST_ITEMS} stories"}
    try:
        out, pending, browser = translate_items(to, items, ip=ip)
    except OverflowError:
        return 429, {"error": "translation rate limit, try again in a few minutes"}
    j = {"to": to, "out": out, "pending": pending}
    if browser:
        j["browser"] = 1
    return 200, j
