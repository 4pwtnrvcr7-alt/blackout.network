#!/usr/bin/env python3
"""BLACKOUT.NETWORK UFO / UAP -> X auto-poster (Dec 2 2026, Matt t287u, rotating cards t291u-t294u).

Deterministic, $0 AI: every NEW UFO / UAP story or sighting from the global free public feeds that /wire reads (wire_hub_sources entries with
category "ufo/uap", 25+ outlets across the US, UK, Europe, Latin America, Asia-Pacific) becomes one X post with the next card of Matt's
approved 10-card black-and-red set (ufo_x_assets/ufo-x-card-<a..k>.jpg.b64, bundled in the image, no external fetch). Cards rotate round-robin
(A B C D F G H I J K; E is not used) and the rotation index is kept in the state file, so a restart never resets to card 1 and two
consecutive posts never use the same card.

Post text (tests/test_ufo_x_poster.py):
  * several concrete factual sentences (never a one-line stub when more facts exist), then  #UFO #UAP #Alien #Extraterrestrial #ET  plus dynamic location hashtags #City #FullState #Country (abbreviations expanded) taken from the
    story's place (hub_place.locate on the headline and summary, the same locator /wire and /map use), then "Live updates at blackout.network."
  * never #latest / #Latest (Matt pt314u). 5 to 8 crisp CamelCase tags (the five required UFO tags plus city, full state and country when known). First-person blog/forum self-posts and titles that date an old archive year (e.g. "Sept 2014") are skipped.
  * never a canned image/AI disclaimer ("Above is an ai image to suggest what they saw.", "image is illustrative", "authentic photos, above screenshot added sharpness only.").
  * never a URL or a dotted domain; <= 280 characters (the headline is trimmed, never a hashtag); location tags are clean PascalCase, no duplicates.
Dedupe: exact link / guid, same headline from the same outlet, and the same story from another outlet (token overlap, 48 h).
First boot (no state file): every item every feed lists right now is seeded as already seen and nothing is posted, so a deploy never back-floods
@BlkoutNtw; a feed that is down at first boot is seeded when it first answers.  Fully isolated: own daemon thread, every call in try/except,
nothing here touches the scanner, push or any DB.  Missing X credentials -> clean dry run (logs the exact text).  Secrets are never logged.

Env: UFO_X_ENABLED (0 since Dec 4 2026: retired, x7_poster is the only X voice) | UFO_X_DRY_RUN (0) | UFO_X_POLL_S (120) | UFO_X_MAX_AGE_MIN (180) | UFO_X_MAX_PER_POLL (2) | UFO_X_MAX_PER_DAY (30) |
UFO_X_MIN_GAP_S (300, pause between posts) | UFO_X_START_IDX (pin the first card of a brand-new state) | UFO_X_STATE (path; default: next to EQ_X_STATE so it shares the earthquake poster's state dir) | UFO_X_IMAGE_DIR (path)
Credentials (Render env): OAuth 1.0a X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET  -or-  OAuth 2.0 user token X_USER_ACCESS_TOKEN."""
import base64, email.utils, html, json, os, re, threading, time, traceback
from datetime import datetime, timezone

import eq_x_poster as X      # reuse the proven X client: OAuth1/2 signing, media upload, create post, Ambiguous / Failed semantics

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "ufo_x_assets")
CARDS = ["a", "b", "c", "d", "f", "g", "h", "i", "j", "k"]          # E (radar chart) and the green cards are not in the rotation
BASE_TAGS = ["UFO", "UAP", "Alien", "Extraterrestrial", "ET"]   # Matt t456u: required on every UFO/UAP post
SIGNOFF = X.SIGNOFF
LIMIT = 280
LONG_LIMIT = 600                                   # @BlkoutNtw is Premium; a refused long post is retried once at <= LIMIT
UA = "BLACKOUT.NETWORK wire hub (+https://blackout.network)"     # the user agent every feed was verified with
HTTP_TIMEOUT = 12
KEEP_S = 4 * 86400
SIMILAR_WINDOW_S = 48 * 3600

STATUS = {"enabled": None, "mode": None, "sources": 0, "seeded": None, "polls": 0, "posted": 0, "dry_run_logged": 0, "errors": 0,
          "last_poll_utc": None, "last_error": None, "creds": None, "next_card": None}


def _log(msg):
    print("ufo_x: " + msg, flush=True)


# ------------------------------------------------------------------ config
def cfg(env=None):
    e = os.environ if env is None else env
    def f(k, d):
        try: return float(e.get(k, d) or d)
        except ValueError: return float(d)
    return {"enabled": str(e.get("UFO_X_ENABLED", "0")).strip() not in ("0", "false", "no", "off", ""),
            "dry_run": str(e.get("UFO_X_DRY_RUN", "0")).strip() in ("1", "true", "yes", "on"),
            "poll_s": max(30, int(f("UFO_X_POLL_S", "120"))), "max_age_min": f("UFO_X_MAX_AGE_MIN", "180"),
            "max_per_poll": int(f("UFO_X_MAX_PER_POLL", "2")), "max_per_day": int(f("UFO_X_MAX_PER_DAY", "30")),
            "min_gap_s": f("UFO_X_MIN_GAP_S", "300"),
            "state": e.get("UFO_X_STATE") or os.path.join(os.path.dirname(e["EQ_X_STATE"]) if e.get("EQ_X_STATE") else HERE, "ufo_x_state.json"),
            "image_dir": e.get("UFO_X_IMAGE_DIR") or ASSETS}


creds = X.creds


# ------------------------------------------------------------------ cards (rotation)
def card_path(key, image_dir=None):
    """Decode ufo-x-card-<key>.jpg.b64 to a real JPEG on local disk once; returns its path (zero external fetch)."""
    src = os.path.join(ASSETS, f"ufo-x-card-{key}.jpg.b64")
    with open(src) as f: raw = base64.b64decode(f.read())
    for d in (image_dir or ASSETS, os.path.join(__import__("tempfile").gettempdir(), "ufo_x_cards")):
        try:
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, f"ufo-x-card-{key}.jpg")
            same = False
            if os.path.exists(p):
                with open(p, "rb") as f: same = f.read() == raw
            if not same:
                with open(p, "wb") as f: f.write(raw)
            return p
        except OSError:
            continue
    raise OSError("cannot materialise the card image")


def start_idx(env, now):
    """Rotation start for a brand-new state file. A host without a persistent disk loses the file on every redeploy; starting from a time-derived
    card (not always card A) means a restart never snaps back to card 1. UFO_X_START_IDX pins it (tests)."""
    e = os.environ if env is None else env
    try: return int(e.get("UFO_X_START_IDX")) % len(CARDS)
    except (TypeError, ValueError): return int(now // 1800) % len(CARDS)


def next_card(st):
    """The card the next post uses (round-robin on the persisted index)."""
    return CARDS[int(st.get("card_idx") or 0) % len(CARDS)]


def advance_card(st):
    st["last_card"] = next_card(st)
    st["card_idx"] = (int(st.get("card_idx") or 0) + 1) % len(CARDS)


# ------------------------------------------------------------------ text
_URLISH = re.compile(r"https?://|www\.|[A-Za-z0-9-]\.(?:com|net|org|io|co|gov|edu|info|me|us|app|ly|news|xyz|tv|uk|de|fr|it|es|br|mx|jp|kr)\b", re.I)
_COUNTRY_TAG = {"United Kingdom": "UK", "United States": "USA", "United Arab Emirates": "UAE", "Russian Federation": "Russia",
                "Czech Republic": "Czechia"}
_JUNK_HEAD = [re.compile(r"^\s*UFO Sightings Daily\s*:\s*", re.I),
              re.compile(r"[,.\s]*(?:UAP|UFO)\s+Sighting\s+News\.?(?:\s*(?:VIDEO|PHOTO|IMAGE)S?!*)?\s*$", re.I),
              re.compile(r"\s*\|\s*(?:Reality Check|NewsNation|Metro|Express).*$", re.I),
              re.compile(r"\s*[-\u2013\u2014|]\s*(?:The Debrief|Liberation Times|UFO Chronicles|Latest UFO Sightings).*$", re.I)]


def clean_headline(t):
    t = html.unescape(re.sub(r"<[^>]+>", " ", str(t or "")))
    t = re.sub(r"https?://\S+|www\.\S+", " ", t)
    for rx in _JUNK_HEAD: t = rx.sub("", t)
    t = re.sub(r"\b(?:[A-Za-z]\.){2,}", lambda m: m.group(0).replace(".", ""), t)      # U.S. -> US
    t = re.sub(r"(?<=[A-Za-z0-9])\.(?=[A-Za-z]{2,})", ". ", t)        # no dotted-domain shapes can survive ("St.Helena", "Foo.com")
    t = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", "", t)            # no emoji in public copy
    t = re.sub(r"\s+", " ", t).strip(" \t-\u2013\u2014|:,")
    return t


def _tag(s):
    words = re.findall(r"[A-Za-z0-9]+", re.sub(r"[\u2019']", "", __import__("unicodedata").normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()))
    return "".join(w if (w.isupper() and len(w) <= 4) else w[:1].upper() + w[1:] for w in words)[:24]


def _admin_name(a):
    """'PA' -> 'Pennsylvania' when the offline gazetteer knows it (US states); other strings pass through."""
    if re.fullmatch(r"[A-Z]{2}", a or ""):
        if a == "DC": return "DC"
        try:
            import geo
            n = (geo.gaz().admin1.get("US." + a) or {}).get("name")
            if n: return n
        except Exception:
            pass
    return a


def location_hashtags(label, title=""):
    """'Phoenix, AZ, USA' -> ['Phoenix', 'Arizona', 'USA'];  'Pueblo, CO' -> ['Pueblo', 'Colorado', 'USA'];
    'London, England, United Kingdom' -> ['London', 'England', 'UK'];  'Mexico City, Mexico' -> ['MexicoCity', 'Mexico'].
    2-letter state/province abbreviations always expand to the full name. None / 'Not listed' / 'Global' -> []."""
    lab = str(label or "").strip()
    if not lab or lab.lower() in ("not listed", "global", "none"):
        lab = ""
    try:
        import location_tags as LT
        tags = [t for t in LT.extract(lab, title or "", "") if t]
        if tags:
            return tags
    except Exception:
        pass
    if not lab:
        return []
    parts = [p.strip() for p in lab.split(",") if p.strip()]
    if len(parts) > 3: parts = [parts[0], parts[-2], parts[-1]]
    if parts: parts[-1] = _COUNTRY_TAG.get(parts[-1], parts[-1])
    # expand a 2-letter admin in any slot (not only the 3-part middle or a 2-part first slot)
    for i, part in enumerate(parts):
        if re.fullmatch(r"[A-Z]{2}", part) or re.fullmatch(r"D\.?C\.?", part, re.I):
            parts[i] = _admin_name(part) or part
    out, seen = [], set()
    for p in parts:
        t = _tag(p)
        if t and t.lower() not in seen and not t.isdigit() and t.lower() not in {"latest", "listed"}:
            seen.add(t.lower()); out.append(t)
    return out


_AI_DAY = {"day": None, "n": 0}
_UFO_SYS = ("You rewrite UFO / UAP news in the sharp, urgent, original breaking-news voice of BLACKOUT.NETWORK, a global "
            "threat-monitoring wire. Write a punchy lead sentence (60 to 150 characters) and, when the STORY has enough facts, two or three "
            "more short concrete factual sentences — never a one-line stub if more facts are present, and never invent what is not in the STORY. "
            "Use ONLY facts in the STORY fields: never add names, numbers, dates, places or causes. Never copy the headline word for word. WE ARE THE SOURCE: "
            "never name any outlet, website, platform or account, never credit any source, outlet, agency or person, no 'according to', 'per', 'via', 'reported by'. "
            "Never mention images, photos, cards, illustrations, screenshots, AI-generated visuals, or write any disclaimer about what is shown "
            "(no 'above is an AI image', 'image is illustrative', 'artist's impression', 'authentic photos', 'screenshot added sharpness', or similar). "
            "No hashtags, emoji, URLs or quotes. Answer with ONLY "
            'a JSON object: {"headline": "<the lead sentence>", "sentences": ["<optional extra factual sentence>", "..."]}')


def rewrite_headline(headline, summary=None, opener=None):
    """Our-own-voice headline: grok rewrite when an xAI key is set (grounded: every number must be in the story, no outlet, not a copy),
    else / on any failure the deterministic own_voice cleanup. Never raises. Capped at UFO_X_AI_MAX calls per ET day."""
    import x_attrib as AT, json, time as _t, os as _o
    base = AT.own_voice(clean_headline(headline))
    if (headline, summary) in _RW_CACHE: return _RW_CACHE[(headline, summary)]
    out = _rewrite(base, summary, opener)
    if len(_RW_CACHE) > 200: _RW_CACHE.clear()
    _RW_CACHE[(headline, summary)] = out
    return out


_RW_CACHE = {}


def _rewrite(base, summary, opener):
    import x_attrib as AT, json, time as _t, os as _o
    try:
        if _o.environ.get("UFO_X_AI", "1") == "0" or not (_o.environ.get("XAI_API_KEY") or "").strip(): return base
        day = _t.strftime("%Y-%m-%d", _t.gmtime(_t.time() - 5 * 3600))
        if _AI_DAY["day"] != day: _AI_DAY.update(day=day, n=0)
        if _AI_DAY["n"] >= int(_o.environ.get("UFO_X_AI_MAX", "150")): return base
        _AI_DAY["n"] += 1
        import wire_x_poster as W
        story = {"headline": base, "summary": clean_headline(AT.strip_attribution(summary or ""))[:500]}
        msgs = [{"role": "system", "content": _UFO_SYS}, {"role": "user", "content": "STORY: " + json.dumps(story, ensure_ascii=False)}]
        content, _usd = W.call_xai(msgs, (_o.environ.get("WIRE_X_MODEL") or "grok-4.3").strip(), opener=opener)
        m = re.search(r"\{.*\}", content or "", re.S)
        j = json.loads(m.group(0)) if m else {}
        new = clean_headline(AT.sanitize_post_text(str(j.get("headline") or "")))
        src = base + " " + story["summary"]
        if not (40 <= len(new) <= 170) or AT.is_verbatim(new, base) or AT.has_attribution(new) or AT.has_image_filler(new) or X.has_link(new) or "#" in new or "@" in new: return base
        if not set(W._numbers(new)) <= set(W._numbers(src)): return base
        return new
    except Exception:
        return base


def _body_sentences(summary, head):
    """Up to 3 whole, attribution-free, image-filler-free summary sentences that add something beyond the headline."""
    import x_attrib as AT
    s = clean_headline(AT.sanitize_post_text(clean_headline(summary)))
    parts = [x.strip() for x in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])", s) if x.strip()]
    seen = set(re.findall(r"[a-z0-9]+", head.lower())); out = []
    for x in parts:
        if len(x) < 30 or not re.search(r"[.!?]$", x) or re.search(r"(?:read more|appeared first|click here|subscribe)", x, re.I): continue
        w = set(re.findall(r"[a-z0-9]+", x.lower()))
        if w and len(w & seen) / len(w) > 0.6: continue
        out.append(x); seen |= w
        if len(out) >= 3: break
    return out


def build_text(headline, label=None, summary=None, max_chars=None, rewrite=False, opener=None):
    """Headline (+ up to 3 summary sentences when `summary` and room allow) + 5-8 crisp CamelCase hashtags + sign-off. Only the headline is
    ever trimmed. No outside outlet is ever named (Matt t384u). Never #latest. Never an image/AI disclaimer line."""
    import x_attrib as AT
    max_chars = max_chars or LIMIT
    base = [b for b in BASE_TAGS]
    loc = [t for t in location_hashtags(label, " ".join(x for x in (headline, summary or "") if x)) if t.lower() not in {b.lower() for b in base}]
    tags, seen = [], set()
    # Required UFO tags first so the 7/8 cap can never drop them, then city / full state / country.
    for t in (base + loc):
        if t and t.lower() not in seen and t.lower() != "latest" and (t in base or len(tags) < 8):
            seen.add(t.lower()); tags.append(t)
            if len(tags) >= 8: break
    tagline = " ".join("#" + t for t in tags)
    head = (rewrite_headline(headline, summary, opener=opener) if rewrite else AT.own_voice(clean_headline(headline))) or "UFO / UAP report"
    head = AT.sanitize_post_text(head)
    sents = _body_sentences(summary, head) if summary else []
    while True:
        body = " ".join(sents)
        mid = f"{head}\n\n{body}" if body else head
        out = AT.sanitize_post_text(f"{mid}\n\n{tagline}\n\n{SIGNOFF}")
        if len(out) <= max_chars: return out
        if sents: sents.pop(); continue
        break
    room = max_chars - (len(tagline) + len(SIGNOFF) + 4)
    if len(head) > room:
        cut = head[:max(10, room - 1)]
        sp = cut.rfind(" ")
        if sp >= 25: cut = cut[:sp]
        head = cut.rstrip(" ,;:-\u2013\u2014") + "\u2026"
    return AT.sanitize_post_text(f"{head}\n\n{tagline}\n\n{SIGNOFF}")


_TAG_RX = re.compile(r"(?<!\w)#[A-Za-z][A-Za-z0-9]*")


def text_ok(t, max_chars=None):
    import x_attrib as AT
    if len(t) > (max_chars or LIMIT) or AT.has_attribution(t) or AT.has_image_filler(t) or _URLISH.search(t) or X.has_link(t) or not t.rstrip().endswith(SIGNOFF): return False
    try:   # Dec 4 2026 (Matt pt481u): every post is English
        import wire_translate as _WTR
        if not _WTR.english_ok(t): return False
    except Exception: pass
    tags = _TAG_RX.findall(t)
    if not (5 <= len(tags) <= 8): return False
    if any(x.lower() == "#latest" for x in tags): return False
    if not all(x[1:2].isupper() for x in tags): return False
    return all(x in tags for x in ("#UFO", "#UAP", "#Alien", "#Extraterrestrial", "#ET"))


# ------------------------------------------------------------------ quality (Matt pt314u: no raw first-person blog/forum self-posts, no dated archive years)
_FIRST_PERSON = [
    re.compile(r"^\s*I\s+(?:update|updated|found|saw|just|posted|uploaded|made|wanted|thought|filmed|caught|took|shot|got|have|had|am|was|came|noticed|captured)\b", re.I),
    re.compile(r"^\s*My\s+", re.I),                                                    # "My encounter ..."; not Myanmar (no space)
    re.compile(r"\bif anyone(?:['’]s| is)? interested\b", re.I),
    re.compile(r"\bcheck out my\b", re.I),
    re.compile(r"\bthis old post\b", re.I),
    re.compile(r"^\s*(?:please\s+)?(?:re-?post(?:ing|ed)?|bump)\b", re.I),
    re.compile(r"^\s*(?:hi|hey|hello)\s+(?:guys|everyone|all|friends)\b", re.I),
    re.compile(r"\bwhat do you (?:guys |all )?think\b", re.I),
]
_ARCHIVE_YEAR = re.compile(
    r"\b(?:(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?,?\s+)?((?:19|20)\d{2})\b",
    re.I,
)


def quality_ok(item):
    """False for raw first-person blog/forum self-posts and titles that explicitly date an old archive year (e.g. 'Sept 2014')."""
    title = clean_headline((item or {}).get("title") if isinstance(item, dict) else item) or ""
    summary = clean_headline((item or {}).get("summary") or "") if isinstance(item, dict) else ""
    text = (title + " " + summary).strip()
    if not title or len(title) < 20: return False
    if any(rx.search(title) or rx.search(text) for rx in _FIRST_PERSON): return False
    try:
        year_now = int(time.strftime("%Y", time.gmtime()))
    except Exception:
        year_now = 2026
    cutoff = year_now - 2                                                   # 2024 and earlier, when today is 2026
    for m in _ARCHIVE_YEAR.finditer(title):
        try:
            if int(m.group(1)) <= cutoff: return False
        except (TypeError, ValueError):
            continue
    return True


# ------------------------------------------------------------------ feeds
def feed_sources():
    """[{id, url, name, pure}] for every live-hub UFO / UAP feed (single source of truth: wire_hub_sources)."""
    try:
        import wire_hub_sources as WS
        return [{"id": s["id"], "url": s["url"], "name": s.get("name") or s["id"], "pure": s.get("pure") == 2}
                for s in WS.S if s.get("cat") == "ufo/uap"]
    except Exception as ex:
        _log(f"cannot load the feed catalog: {ex}")
        return []


_TAGRX = re.compile(r"<[^>]+>")


def _when(v):
    v = str(v or "").strip()
    if not v: return None
    try:
        d = email.utils.parsedate_to_datetime(v)
        if d.tzinfo is None: d = d.replace(tzinfo=timezone.utc)
        return d.timestamp()
    except (TypeError, ValueError):
        pass
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d):(\d\d)(?:\.\d+)?\s*(Z|[+-]\d\d:?\d\d)?$", v)
    if not m: return None
    y, mo, d, h, mi, s, tz = m.groups()
    try: t = datetime(int(y), int(mo), int(d), int(h), int(mi), int(s), tzinfo=timezone.utc).timestamp()
    except ValueError: return None
    if tz and tz != "Z":
        sign = 1 if tz[0] == "+" else -1; z = tz[1:].replace(":", "")
        t -= sign * (int(z[:2]) * 60 + int(z[2:])) * 60
    return t


def parse_feed(xml_bytes):
    """RSS 2.0 / Atom -> [{title, link, guid, pub, summary}]. Never raises."""
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        try: root = ET.fromstring(re.sub(rb"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", b"&amp;", xml_bytes))
        except ET.ParseError: return []
    out = []
    for el in root.iter():
        nm = el.tag.rsplit("}", 1)[-1]
        if nm not in ("item", "entry"): continue
        d = {"title": "", "link": "", "guid": "", "pub": None, "summary": ""}
        for ch in el:
            cn = ch.tag.rsplit("}", 1)[-1].lower()
            if cn == "title": d["title"] = (ch.text or "").strip()
            elif cn == "link":
                href = ch.get("href")
                if href and ch.get("rel") in (None, "alternate"): d["link"] = d["link"] or href.strip()
                elif ch.text and ch.text.strip(): d["link"] = d["link"] or ch.text.strip()
            elif cn in ("pubdate", "published", "updated", "date", "issued") and ch.text and d["pub"] is None: d["pub"] = _when(ch.text)
            elif cn in ("description", "summary", "content", "encoded") and ch.text and not d["summary"]:
                d["summary"] = " ".join(html.unescape(_TAGRX.sub(" ", html.unescape(ch.text))).split())[:600]
            elif cn in ("guid", "id") and ch.text: d["guid"] = ch.text.strip()
        if d["title"] and (d["link"] or d["guid"]): out.append(d)
    return out


def on_topic(item, src):
    if src.get("pure"): return True
    try:
        import wire_relevance as WR
        return bool(WR.UAP_RX.search(item["title"]))
    except Exception:
        return bool(re.search(r"\b(ufos?|uaps?|ovnis?|unidentified (?:flying|aerial|anomalous)|flying saucers?|extraterrestrial)\b", item["title"], re.I))


def locate(item, src):
    """Readable place label for the story ('Lancaster, PA, USA'), or None."""
    try:
        import hub_place as HP
        return HP.locate(item["title"], item.get("summary") or "", "", src.get("name") or "").get("label")
    except Exception as ex:
        _log(f"locate failed: {type(ex).__name__}")
        return None


def fetch_one(requests, src):
    r = requests.get(src["url"], headers={"User-Agent": UA, "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"},
                     timeout=HTTP_TIMEOUT)
    if r.status_code != 200: raise RuntimeError(f"HTTP {r.status_code}")
    return parse_feed(r.content)


def fetch_all(requests, srcs):
    from concurrent.futures import ThreadPoolExecutor
    res = {}
    def one(s):
        try: return s["id"], fetch_one(requests, s)
        except Exception as ex: return s["id"], f"{type(ex).__name__}: {str(ex)[:80]}"
    with ThreadPoolExecutor(max_workers=8) as ex:
        for k, v in ex.map(one, srcs): res[k] = v
    return res


# ------------------------------------------------------------------ dedupe + state
_STOP = set("that this with from have after over were their about into than they them been said says will would could amid more most what when where "
            "ufo ufos uap uaps new news video report reports".split())


def toks(t):
    return sorted({w for w in re.findall(r"[a-z0-9]+", clean_headline(t).lower()) if len(w) >= 4 and w not in _STOP})


def norm_link(u):
    u = re.sub(r"^https?://(www\.)?", "", str(u or "").strip().lower())
    return re.sub(r"[?#].*$", "", u).rstrip("/")


def keys_of(item, src):
    ks = {"l:" + norm_link(item.get("link")), "t:%s|%s" % (src["id"], re.sub(r"\W+", "", clean_headline(item["title"]).lower()))}
    if item.get("guid"): ks.add("g:" + item["guid"][:300])
    return ks


def is_duplicate(item, src, st, now):
    """Same link / guid, same headline from the same outlet, or the same story from another outlet within 48 h."""
    ks = keys_of(item, src)
    known = st["keys"]
    if any(k in known for k in ks): return True
    a = set(toks(item["title"]))
    if len(a) >= 3:
        for r in st["events"]:
            if now - r.get("ts", 0) > SIMILAR_WINDOW_S: continue
            b = set(r.get("toks") or [])
            s = len(a & b)
            if s >= 3 and s >= 0.6 * min(len(a), len(b)): return True
    return False


def remember(st, item, src, status, now):
    ks = keys_of(item, src)
    for k in ks: st["keys"][k] = int(now)
    rec = {"src": src["id"], "title": clean_headline(item["title"])[:200], "toks": toks(item["title"]), "ts": int(now), "status": status, "tries": 0}
    st["events"].append(rec)
    return rec


def load_state(path):
    try:
        with open(path) as f: s = json.load(f)
        if isinstance(s, dict) and isinstance(s.get("events"), list) and isinstance(s.get("keys"), dict): return s
    except (OSError, ValueError):
        pass
    return None


def save_state(path, s):
    tmp = path + ".tmp"
    with open(tmp, "w") as f: json.dump(s, f)
    os.replace(tmp, path)


def prune(st, now):
    st["events"] = [r for r in st["events"] if now - r.get("ts", 0) <= KEEP_S]
    st["keys"] = {k: v for k, v in st["keys"].items() if now - v <= KEEP_S}


# ------------------------------------------------------------------ poll
def poll_once(requests=None, env=None, now=None, feeds=None):
    """One pass over every UFO / UAP feed. Returns what happened. Never raises. `feeds` ({source id: items | error string}) is for tests."""
    out = {"seeded": 0, "posted": [], "dry": [], "skipped": 0, "failed": [], "error": None, "cards": []}
    try:
        c = cfg(env); now = time.time() if now is None else now
        if not c["enabled"]: out["error"] = "disabled"; return out
        if requests is None:
            import requests as _rq; requests = _rq
        srcs = feed_sources(); STATUS["sources"] = len(srcs)
        st = load_state(c["state"]); first = st is None
        if first: st = {"v": 1, "created": int(now), "events": [], "keys": {}, "seeded": {}, "card_idx": start_idx(env, now), "last_card": None}
        st.setdefault("seeded", {}); st.setdefault("card_idx", 0)
        res = feeds if feeds is not None else fetch_all(requests, srcs)
        if not any(isinstance(v, list) for v in res.values()):
            out["error"] = "no UFO / UAP feed reachable"; STATUS["errors"] += 1; STATUS["last_error"] = out["error"]; return out
        by_id = {s["id"]: s for s in srcs}
        for sid, items in res.items():
            if not isinstance(items, list): continue
            src = by_id.get(sid) or {"id": sid, "name": sid, "pure": True, "url": ""}
            if not st["seeded"].get(sid):
                for it in [i for i in items if isinstance(i, dict) and i.get("title")]:   # first answer of this feed: everything it lists now is already seen
                    if not is_duplicate(it, src, st, now): remember(st, it, src, "seeded", now); out["seeded"] += 1
                    else:
                        for k in keys_of(it, src): st["keys"].setdefault(k, int(now))
                st["seeded"][sid] = True
        if out["seeded"]:
            STATUS["seeded"] = (STATUS.get("seeded") or 0) + out["seeded"]
            _log(f"{'first boot' if first else 'late seed'}: seeded {out['seeded']} existing items as seen, nothing posted")
        if first:
            save_state(c["state"], st); return out
        kind, cr = creds(env); live = bool(kind) and not c["dry_run"]
        STATUS["mode"] = ("live-" + kind) if live else ("dry-run (UFO_X_DRY_RUN=1)" if c["dry_run"] else "dry-run (no X credentials)")
        today0 = int(now) - int(now) % 86400
        sent_today = sum(1 for r in st["events"] if r["status"] == "posted" and r.get("ts", 0) >= today0)
        last_post = max([r.get("ts", 0) for r in st["events"] if r["status"] in ("posted", "unknown")] or [0])
        n_poll = 0
        cand = []
        for sid, items in res.items():
            if not isinstance(items, list): continue
            src = by_id.get(sid) or {"id": sid, "name": sid, "pure": True, "url": ""}
            for it in items:
                if not isinstance(it, dict) or not it.get("title"): continue
                if st["seeded"].get(sid) and it["pub"] is not None: cand.append((it["pub"], it, src))
        # undated items are never posted (the baseline pass records them); newest-first would flood, so post oldest-first within the window
        for pub, it, src in sorted(cand, key=lambda x: x[0]):
            age_min = (now - pub) / 60.0
            if any(k in st["keys"] for k in keys_of(it, src)): continue
            if age_min > c["max_age_min"] or age_min < -60:
                remember(st, it, src, "stale", now); out["skipped"] += 1; continue
            if not on_topic(it, src):
                remember(st, it, src, "offtopic", now); out["skipped"] += 1; continue
            if len(clean_headline(it["title"])) < 20:          # "UFO-Mail 436"-style stubs are not worth a public post
                remember(st, it, src, "short", now); out["skipped"] += 1; continue
            if not quality_ok(it):
                remember(st, it, src, "unworthy", now); out["skipped"] += 1; continue
            if is_duplicate(it, src, st, now):
                remember(st, it, src, "dup", now); out["skipped"] += 1; continue
            if n_poll >= c["max_per_poll"] or sent_today >= c["max_per_day"]:
                continue                                       # not recorded: it waits for the next poll while it is still fresh
            if live and last_post and now - last_post < c["min_gap_s"]: continue
            label = locate(it, src)
            text = build_text(it["title"], label, summary=it.get("summary"), max_chars=LONG_LIMIT, rewrite=True)
            if not text_ok(text, LONG_LIMIT):
                text = build_text(it["title"], label, rewrite=True)
            if not text_ok(text):
                remember(st, it, src, "badtext", now); out["skipped"] += 1; _log(f"refusing {src['id']}: text failed the checks"); continue
            if not live:
                _log(f"DRY RUN ({STATUS['mode']}) would post {src['id']} with card {next_card(st).upper()}:\n{text}")
                remember(st, it, src, "dry", now); out["dry"].append(text); STATUS["dry_run_logged"] += 1
                advance_card(st); n_poll += 1; continue
            rec = remember(st, it, src, "pending", now); rec["label"] = label
            card = next_card(st); rec["card"] = card
            save_state(c["state"], st)                         # write-ahead: a crash after this point can never re-post
            try:
                mid = X.upload_image(requests, kind, cr, card_path(card, c["image_dir"]))
                try:
                    pid = X.create_post(requests, kind, cr, text, mid)
                except X.Failed:
                    if len(text) <= LIMIT: raise
                    text = build_text(it["title"], label, rewrite=True)   # long post refused, nothing exists: one short retry
                    pid = X.create_post(requests, kind, cr, text, mid)
                rec["status"] = "posted"; rec["ts"] = int(now); rec["post_id"] = pid
                out["posted"].append(pid); out["cards"].append(card); STATUS["posted"] += 1; sent_today += 1; n_poll += 1; last_post = now
                advance_card(st)
                _log(f"posted {src['id']} card {card.upper()} -> post {pid}")
            except X.Ambiguous as ex:
                rec["status"] = "unknown"; advance_card(st); STATUS["errors"] += 1; STATUS["last_error"] = f"create: {ex}"[:200]
                _log(f"create-post outcome unknown for {src['id']} ({ex}); not retrying so it cannot double post")
            except X.Failed as ex:
                # definite failure before any post existed: forget it so the next poll retries (3 tries, while the story is still fresh)
                fk = "l:" + norm_link(it.get("link")); fails = st.setdefault("fails", {})
                fails[fk] = fails.get(fk, 0) + 1
                if fails[fk] < 3:
                    st["events"].remove(rec)
                    for k in keys_of(it, src): st["keys"].pop(k, None)
                else:
                    rec["status"] = "failed_final"
                out["failed"].append(str(ex)[:200]); STATUS["errors"] += 1; STATUS["last_error"] = str(ex)[:200]
                _log(f"failed {src['id']}: {str(ex)[:200]}")
            save_state(c["state"], st)
        STATUS["next_card"] = next_card(st).upper()
        prune(st, now); save_state(c["state"], st)
    except Exception as ex:
        out["error"] = f"{type(ex).__name__}: {ex}"[:300]; STATUS["errors"] += 1; STATUS["last_error"] = out["error"]
        _log("poll error " + out["error"])
    return out


def loop():
    time.sleep(35)
    c = cfg(); kind, _ = creds()
    STATUS.update(enabled=c["enabled"], creds=kind or "none")
    _log(f"init enabled={c['enabled']} dry_run_env={c['dry_run']} creds={kind or 'none'} -> {'LIVE' if (kind and not c['dry_run']) else 'DRY RUN (no posts)'} "
         f"poll={c['poll_s']}s feeds={len(feed_sources())} cards={len(CARDS)} ({''.join(k.upper() for k in CARDS)})")
    try: _log(f"card image ready: {os.path.getsize(card_path(CARDS[0], c['image_dir']))} bytes")
    except Exception as ex: _log(f"card image problem: {ex}")
    if not c["enabled"]: return
    while True:
        try:
            poll_once()
            STATUS["polls"] += 1; STATUS["last_poll_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        except Exception:
            traceback.print_exc()
        time.sleep(cfg()["poll_s"])


def start():
    """Start the poster thread. Never raises, never blocks."""
    try:
        threading.Thread(target=loop, name="ufo-x-poster", daemon=True).start()
    except Exception as ex:
        _log(f"could not start: {ex}")


def status():
    return dict(STATUS)
