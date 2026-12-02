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
     are a few percent of the feed), batched 12 strings per call, hard daily cap BN_WTR_XAI_DAILY_USD (default 0.25, ET day; spend kept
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
MEM_MAX = 40000
DET_MAX = 20000


def on():
    return os.environ.get("BN_WTR", "1") != "0"


def _key(to, text):
    return hashlib.sha1((to + "\x00" + text).encode("utf-8")).hexdigest()


def _db():
    c = sqlite3.connect(DB, timeout=5)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("CREATE TABLE IF NOT EXISTS tr (k TEXT PRIMARY KEY, lang TEXT, src_lang TEXT, src TEXT, out TEXT, created REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS spend (day TEXT PRIMARY KEY, usd REAL, calls INTEGER)")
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


def xai_spent_today():
    try:
        c = _db()
        try:
            r = c.execute("SELECT usd FROM spend WHERE day=?", (_et_day(),)).fetchone()
        finally:
            c.close()
        return float(r[0]) if r else 0.0
    except sqlite3.Error:
        return 0.0


def _xai_add(usd):
    try:
        c = _db()
        try:
            c.execute("INSERT INTO spend VALUES(?,?,1) ON CONFLICT(day) DO UPDATE SET usd=usd+excluded.usd, calls=calls+1", (_et_day(), usd))
            c.commit()
        finally:
            c.close()
    except sqlite3.Error:
        pass


def xai_ok(to):
    return to == "en" and xai_on() and xai_spent_today() < _fenv("BN_WTR_XAI_DAILY_USD", 0.25)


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
    """Drains the queue in small same-language batches (one engine call carries up to 3 strings)."""
    while True:
        first = _S["q"].get()
        batch, later = [first], []
        while len(batch) < 12:
            try:
                nxt = _S["q"].get_nowait()
            except queue.Empty:
                break
            (batch if nxt[0] == first[0] else later).append(nxt)
        for x in later:            # other languages go back in line
            try:
                _S["q"].put_nowait(x)
            except queue.Full:
                _S["queued"].discard(x)
        to = first[0]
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
                _S["backoff_s"] = min(900.0, max(30.0, _S["backoff_s"] * 2))
                _S["backoff_until"] = time.time() + _S["backoff_s"]
        except Exception as ex:
            _S["errors"] += 1
            _S["last_error"] = f"{time.strftime('%H:%M:%S')} {type(ex).__name__}: {str(ex)[:160]}"
            _S["backoff_s"] = min(900.0, max(5.0, _S["backoff_s"] * 2))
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


def enqueue(to, text):
    if not text or not on():
        return False
    key = (to, text)
    if key in _S["queued"]:
        return True
    try:
        _S["q"].put_nowait(key)
    except queue.Full:
        return False
    _S["queued"].add(key)
    _ensure_worker()
    return True


# ------------------------------------------------------------------ Wire items
FIELDS = ("h", "s", "d")


def _detect_item(d):
    blob = " ".join(str(d.get(f) or "") for f in FIELDS)
    k = hashlib.sha1(blob.encode("utf-8")).hexdigest()
    m = _S["det"]
    v = m.get(k)
    if v is None:
        v = detect(blob)
        m[k] = v
        while len(m) > DET_MAX:
            m.popitem(last=False)
    return v


def apply(d, to="en"):
    """Translate one serialized Wire item in place (cache only; misses are queued, item gets tp=1). Never raises."""
    try:
        if not on() or not isinstance(d, dict):
            return d
        if _detect_item(d) == "en":
            return d
        orig = {f: d.get(f) or "" for f in FIELDS}
        out, src, pending = {}, "", False
        for f in FIELDS:
            t = orig[f]
            if not t:
                continue
            if detect(t) == "en" and f != "h" and len(t) < 40:
                continue
            v = cached(to, t)
            if v is None:
                pending = True
                enqueue(to, t)
                _S["misses"] += 1
                continue
            _S["hits"] += 1
            out[f] = v[0]
            src = src or v[1]
        if src and _same(src, to):
            return d            # engine says it was already English
        if out:
            d["o"] = orig
            d["ol"] = src or ""
            if d.get("xu") and "h" in out and orig["h"]:
                q0 = urllib.parse.quote(orig["h"][:240], safe="")
                q1 = urllib.parse.quote(out["h"][:240], safe="")
                if q0 in d["xu"]:
                    d["xu"] = d["xu"].replace(q0, q1, 1)
            d.update(out)
        if pending:
            d["tp"] = 1
            if "o" not in d:
                d["o"] = orig
        return d
    except Exception as ex:
        _S["errors"] += 1
        _S["last_error"] = f"apply: {type(ex).__name__}: {str(ex)[:160]}"
        return d


def text_en(t):
    """English for one display string (story pages): cached translation, else the original (and the string is queued). Never raises."""
    try:
        if not on() or not t or detect(t) == "en":
            return t
        v = cached("en", t)
        if v is None:
            enqueue("en", t)
            return t
        return v[0] or t
    except Exception:
        return t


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
            "mem": len(_S["mem"]), "queue": _S["q"].qsize(), "calls_today": _S["calls_today"], "daily_cap": DAILY,
            "calls": _S["calls"], "hits": _S["hits"], "misses": _S["misses"], "same_lang": _S["same"], "errors": _S["errors"],
            "last_error": _S["last_error"], "backoff_s": _S["backoff_s"],
            "backoff_left_s": max(0, round(_S["backoff_until"] - time.time(), 1)), "langs": len(LANGS),
            "google": {"ok": gtx_ok(), "calls_ok": _S["gtx_ok"], "refused": _S["gtx_err"],
                       "paused_left_s": max(0, round(_S["gtx_until"] - time.time()))},
            "xai": {"on": xai_on(), "model": XAI_MODEL, "calls": _S["xai_calls"], "errors": _S["xai_err"],
                    "spent_today_usd": round(xai_spent_today(), 4), "daily_cap_usd": _fenv("BN_WTR_XAI_DAILY_USD", 0.25)}}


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
