#!/usr/bin/env python3
"""BLACKOUT.NETWORK all-category /wire -> X auto-poster (Dec 2 2026, Matt t309u-t310u: "5 and up", 100 a day, our cards, no links).

Every NEW Rank 5+ story on /wire in one of the 18 topic categories below becomes one X post: an alert header, a short grounded write-up
(xAI grok-4.3, deterministic template fallback), 5 to 7 hashtags and the sign-off, with one of that category's approved 4096x4096 cards
(wire_x_assets/<key>.jpg.b64 = card 01, plus wire_x_assets/<key>/02..10.jpg.b64, 10 cards for every topic; bundled in the image, decoded
to local disk when posted, no external fetch). Cards rotate round-robin per category; the next index per category is persisted in the
state file (card_idx), so restarts never reset to card 1 and a category never repeats a card twice in a row.

  Covered (18): conflict politics scandal unrest crime deaths people patents disease weather wreck infra hazard space cyber markets faith other
  Never posted here: quake (eq_x_poster.py, M5.0+) and uap (ufo_x_poster.py), so nothing is ever double posted.

Source of truth is the live Wire itself: GET <node>/api/wire_tl (the same items, ranks r, category keys k, places and wire_tags hashtags
visitors see), read with the worker's own allow-listed user agent. Read-only; this never touches the scanner, push, scoring or any DB.

Rules (tests/test_wire_x_poster.py):
  * Post text NEVER carries a URL, www., an e-mail or ANY bare domain (reuters.com, bbc.co.uk, foo.gov, blackout.network ...): X bills a
    post with a link at $0.200 instead of $0.015. sanitize() strips every such token from model output, headlines, summaries and outlet
    names; text_ok() re-checks the final text and refuses to post on any hit. The brand lives on the card watermark only.
  * Rank >= WIRE_X_MIN_RANK (5) only, highest rank first, newest first within a rank. Hard cap WIRE_X_MAX_PER_DAY (100) per ET calendar
    day, soft cap WIRE_X_MAX_PER_HOUR (12), at least WIRE_X_MIN_GAP_S (150) between posts, WIRE_X_MAX_PER_POLL (1). A story that waits for
    pacing is not recorded, so it posts on a later poll while it is still fresh (first seen within WIRE_X_MAX_AGE_MIN, 180).
  * One post per story, ever: dedupe by Wire id, every source link (normalised), the normalised headline hash and a token-overlap
    check against everything posted in the last 48 h. Write-ahead state, so a crash after an upload can never re-post.
  * First boot (no state file): every story the Wire lists right now is seeded as already seen and NOTHING is posted, so a deploy never
    back-floods @BlkoutNtw. If the Wire cannot be read at boot, nothing posts until a seed pass succeeds.
  * Write-up: grok-4.3, reasoning_effort "none", JSON mode, strictly from the Wire story fields. Every number in the write-up must appear
    in the story data, else the template is used. Daily xAI budget WIRE_X_XAI_MAX_USD_DAY ($1.00); over it, or on any error, the
    deterministic template (headline + summary + outlet) is used. No Media Metadata / alt-text call is ever made.
  * Length: X weighted count <= WIRE_X_MAX_CHARS (600; @BlkoutNtw is Premium). If X rejects the long text (4xx, no post exists), the
    same story is retried once at once with a <= 280 version.
  * Fully isolated daemon thread, every call in try/except. Missing X credentials or WIRE_X_DRY_RUN=1 -> dry run that logs the exact text.
    Secrets (X_*, XAI_API_KEY) are never logged or returned by status().

Env: WIRE_X_ENABLED (0 unless set) | WIRE_X_DRY_RUN (0) | WIRE_X_MIN_RANK (5) | WIRE_X_MAX_PER_DAY (100) | WIRE_X_MAX_PER_HOUR (12) |
WIRE_X_MIN_GAP_S (150) | WIRE_X_MAX_PER_POLL (1) | WIRE_X_POLL_S (90) | WIRE_X_MAX_AGE_MIN (180) | WIRE_X_MAX_CHARS (600) |
WIRE_X_CATS (comma subset of the 18) | WIRE_X_AI (1) | WIRE_X_MODEL (grok-4.3) | WIRE_X_XAI_MAX_USD_DAY (1.00) |
WIRE_X_NODE (BN_WORKER_NODE_URL or https://blackout.network) | WIRE_X_STATE (path; default next to EQ_X_STATE) | WIRE_X_IMAGE_DIR (path)
Credentials: the same OAuth 1.0a X_API_KEY / X_API_SECRET / X_ACCESS_TOKEN / X_ACCESS_TOKEN_SECRET as eq_x_poster; XAI_API_KEY."""
import base64, hashlib, html, json, os, re, struct, tempfile, threading, time, traceback, unicodedata, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

import x_attrib as AT      # strips every outside outlet / platform attribution (Matt t384u: "We are the source")
import eq_x_poster as X      # the proven X client: OAuth1/2 signing, media upload (tweet_image), create post, Ambiguous / Failed

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "wire_x_assets")
SIGNOFF = X.SIGNOFF                     # "Live updates at blackout.network"
SHORT_LIMIT = 280
CARD_PX = 4096
MAX_BYTES = 5 * 1024 * 1024             # X photo cap
KEEP_S = 4 * 86400
SIMILAR_WINDOW_S = 48 * 3600
UA = "blackout-scanner-worker/1.0 (wire-x-poster)"
XAI_API = "https://api.x.ai/v1"
PRICE_IN, PRICE_OUT = 1.25, 2.50        # USD per million tokens, used only when xAI does not return cost_in_usd_ticks

# key -> (alert header = the card's headline, short beat word for the template)
CATS = {
    "conflict": "CONFLICT UPDATE", "politics": "POLITICAL UPDATE", "scandal": "SCANDAL EXPOSED", "unrest": "CIVIL UNREST REPORTED",
    "crime": "CRIME REPORTED", "deaths": "OBITUARY NOTICE", "people": "PUBLIC FIGURE UPDATE", "patents": "PATENT FILED",
    "disease": "HEALTH ALERT", "weather": "WEATHER & FIRE ALERT", "wreck": "CRASH REPORTED", "infra": "INFRASTRUCTURE ALERT",
    "hazard": "HAZARD ALERT", "space": "SPACE WEATHER ALERT", "cyber": "CYBER THREAT DETECTED", "markets": "MARKETS UPDATE",
    "faith": "RELIGION UPDATE", "other": "DEVELOPING STORY"}
EXCLUDED = ("quake", "uap")             # owned by eq_x_poster / ufo_x_poster
LABELS = {"conflict": "War & conflict", "politics": "Political", "scandal": "Scandals", "unrest": "Civil unrest", "crime": "Crime",
          "deaths": "Obituaries", "people": "People", "patents": "Patents", "disease": "Health alerts", "weather": "Weather & fire",
          "wreck": "Wrecks & crashes", "infra": "Infrastructure", "hazard": "Other hazards", "space": "Space weather", "cyber": "Cyber",
          "markets": "Finance", "faith": "Religion", "other": "Other"}

STATUS = {"enabled": None, "mode": None, "creds": None, "xai_key": None, "min_rank": None, "max_per_day": None, "max_chars": None,
          "cards_loaded": 0, "cards_ok": None, "card_categories": 0, "cards_per_category": {}, "seeded": None, "seed_count": 0, "polls": 0, "posted": 0, "posted_today": 0,
          "dry_run_logged": 0, "skipped": 0, "errors": 0, "ai_writeups": 0, "template_writeups": 0, "xai_usd_today": 0.0,
          "last_poll_utc": None, "last_post_utc": None, "last_error": None}
_LK = threading.Lock()
AI_EXTRA = {}                           # id(item) -> (model finance hashtags, model cashtag) from the last ai_body call (validated in finance_tags)


def _log(msg):
    print("wire_x: " + msg, flush=True)


# ------------------------------------------------------------------ config
def cfg(env=None):
    e = os.environ if env is None else env
    def f(k, d):
        try: return float(e.get(k, d) or d)
        except ValueError: return float(d)
    cats = [c.strip().lower() for c in str(e.get("WIRE_X_CATS") or "").split(",") if c.strip()]
    cats = [c for c in cats if c in CATS] or list(CATS)
    node = (e.get("WIRE_X_NODE") or e.get("BN_WORKER_NODE_URL") or "https://blackout.network").rstrip("/")
    return {"enabled": str(e.get("WIRE_X_ENABLED", "0")).strip().lower() in ("1", "true", "yes", "on"),
            "dry_run": str(e.get("WIRE_X_DRY_RUN", "0")).strip().lower() in ("1", "true", "yes", "on"),
            "min_rank": int(f("WIRE_X_MIN_RANK", "5")), "max_per_day": int(f("WIRE_X_MAX_PER_DAY", "100")),
            "max_per_hour": int(f("WIRE_X_MAX_PER_HOUR", "12")), "min_gap_s": f("WIRE_X_MIN_GAP_S", "150"),
            "max_per_poll": max(1, int(f("WIRE_X_MAX_PER_POLL", "1"))), "poll_s": max(30, int(f("WIRE_X_POLL_S", "90"))),
            "max_age_min": f("WIRE_X_MAX_AGE_MIN", "180"), "max_chars": max(SHORT_LIMIT, int(f("WIRE_X_MAX_CHARS", "600"))),
            "cats": cats, "ai": str(e.get("WIRE_X_AI", "1")).strip() not in ("0", "false", "no", "off"),
            "model": (e.get("WIRE_X_MODEL") or "grok-4.3").strip(), "xai_max_usd": f("WIRE_X_XAI_MAX_USD_DAY", "1.00"),
            "node": node,
            "state": e.get("WIRE_X_STATE") or os.path.join(os.path.dirname(e["EQ_X_STATE"]) if e.get("EQ_X_STATE") else HERE, "wire_x_state.json"),
            "image_dir": e.get("WIRE_X_IMAGE_DIR") or ASSETS}


creds = X.creds


def xai_key_set(env=None):
    e = os.environ if env is None else env
    return bool((e.get("XAI_API_KEY") or "").strip())


# ------------------------------------------------------------------ cards
def jpeg_size(raw):
    """(width, height) from a JPEG's SOF marker, no imaging library needed. None when it is not a JPEG."""
    if raw[:2] != b"\xff\xd8": return None
    i = 2
    while i + 9 < len(raw):
        if raw[i] != 0xFF: i += 1; continue
        m = raw[i + 1]
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7: i += 2; continue
        ln = struct.unpack(">H", raw[i + 2:i + 4])[0]
        if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            h, w = struct.unpack(">HH", raw[i + 5:i + 9]); return w, h
        i += 2 + ln
    return None


def card_files(key, assets=None):
    """Ordered card files for one category (Dec 2 2026, Matt pt315u "Push live on rotation").
    Multi-card set: wire_x_assets/<key>/NN.jpg.b64 (02..10 for all 18 topics: Batch 1+2 pt315u, Batch 3 t318u). Card 01 is the approved v2 card at
    wire_x_assets/<key>.jpg.b64 unless the folder carries its own 01. A category with no folder keeps its single card, so a new
    batch drops in by adding the folder: no code change."""
    a = assets or ASSETS
    d = os.path.join(a, key)
    sub = sorted(f for f in os.listdir(d) if f.endswith(".jpg.b64")) if os.path.isdir(d) else []
    files = [os.path.join(d, f) for f in sub]
    top = os.path.join(a, f"{key}.jpg.b64")
    if os.path.exists(top) and "01.jpg.b64" not in sub: files.insert(0, top)
    return files


def card_count(key, assets=None):
    return len(card_files(key, assets))


def card_bytes(key, idx=0, assets=None):
    files = card_files(key, assets)
    if not files: raise OSError(f"no card for {key}")
    with open(files[idx % len(files)]) as f: return base64.b64decode(f.read())


def card_path(key, image_dir=None, idx=0, assets=None):
    """Decode one card of <key> (rotation index idx) to a real JPEG on local disk; returns its path (zero external fetch)."""
    raw = card_bytes(key, idx, assets)
    n = card_count(key, assets)
    for d in (image_dir or ASSETS, os.path.join(tempfile.gettempdir(), "wire_x_cards")):
        try:
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, f"wire-x-{key}-{idx % n + 1:02d}.jpg")
            same = False
            if os.path.exists(p):
                with open(p, "rb") as f: same = f.read() == raw
            if not same:
                with open(p, "wb") as f: f.write(raw)
            return p
        except OSError:
            continue
    raise OSError("cannot materialise the card image")


def sub_card_path(it, image_dir=None):
    """Dec 4 2026 (Matt pt424u): the story's SUBCATEGORY image (topic_sub.py: a flood gets flood art, never the wildfire card), written
    to local disk, or None so the caller keeps the legacy topic card. 1200x630 JPEG, no baked-in text, no logo. Kill switch BN_OG_SUB=0."""
    try:
        import topic_sub
        k = str(it.get("k") or "")
        hit = topic_sub.pick(str(it.get("id") or ""), k, str(it.get("h") or ""))
        if not hit:
            return None
        body = topic_sub.jpeg(k, hit[0], hit[1])
        if not body:
            return None
    except Exception:
        return None
    for d in (image_dir or ASSETS, os.path.join(tempfile.gettempdir(), "wire_x_cards")):
        try:
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, f"wire-x-sub-{k}-{hit[0]}-{hit[1]:02d}.jpg")
            if not (os.path.exists(p) and os.path.getsize(p) == len(body)):
                with open(p, "wb") as f: f.write(body)
            return p
        except OSError:
            continue
    return None


def check_cards(image_dir=None, assets=None):
    """{key: (w, h, bytes, n_cards)} when EVERY card of the category decodes to a 4096x4096 JPEG under 5 MB (bytes = largest);
    problems listed separately. Checked in memory: nothing is written to disk at startup (a card materialises when it posts)."""
    ok, bad = {}, {}
    for k in CATS:
        try:
            n = card_count(k, assets)
            if not n: bad[k] = "no card"; continue
            big, probs = 0, []
            for i in range(n):
                raw = card_bytes(k, i, assets); wh = jpeg_size(raw)
                if wh == (CARD_PX, CARD_PX) and len(raw) < MAX_BYTES: big = max(big, len(raw))
                else: probs.append(f"#{i + 1} size={wh} bytes={len(raw)}")
            if probs: bad[k] = "; ".join(probs)[:200]
            else: ok[k] = (CARD_PX, CARD_PX, big, n)
        except Exception as ex:
            bad[k] = f"{type(ex).__name__}: {ex}"[:120]
    return ok, bad


def pick_card(st, key, assets=None):
    """Next card index for <key>: per-category round-robin persisted in the state file (card_idx), so restarts and deploys
    continue the cycle, every card shows once per cycle, and a category never repeats the same card twice in a row (n > 1)."""
    n = card_count(key, assets)
    if n <= 0: raise OSError(f"no card for {key}")
    return int((st.get("card_idx") or {}).get(key) or 0) % n, n


def advance_card(st, key, idx, n):
    st.setdefault("card_idx", {})[key] = (idx + 1) % max(1, n)


CARDS_PER_CAT = 10   # every category ships a full 10-card set (Batches 1+2+3, Dec 2 2026)


def full_set(ok, bad=None):
    """(True, []) when all 18 categories loaded cleanly with CARDS_PER_CAT cards each; else (False, [short categories])."""
    short = sorted(k for k in CATS if k not in ok or ok[k][3] != CARDS_PER_CAT)
    return (not short and not bad), short


def rotation_summary(ok):
    multi = sum(1 for v in ok.values() if v[3] > 1)
    total = sum(v[3] for v in ok.values())
    multi_cards = sum(v[3] for v in ok.values() if v[3] > 1)
    return f"{multi_cards}+{total - multi_cards}={total} cards across {len(ok)} categories ({multi} rotating, {len(ok) - multi} single)"


# ------------------------------------------------------------------ the no-URL / no-domain guard
_TLDS = ("com|net|org|gov|edu|mil|int|io|co|ai|app|dev|info|biz|news|xyz|tv|me|ly|us|uk|ca|au|nz|de|fr|it|es|nl|be|ch|at|se|no|dk|fi|ie|pl|pt|"
         "ru|ua|cn|jp|kr|in|pk|bd|id|my|sg|ph|th|vn|hk|tw|br|mx|ar|cl|pe|ve|za|ng|ke|eg|il|ir|iq|sa|ae|qa|tr|gr|cz|hu|ro|online|site|live|"
         "media|network|press|world|today|tech|global|blog|cloud|link|store|shop|club|space|top|website|page|one|asia|eu|ly|gl|cc|to|fm|am|ws|la")
_URL_RX = re.compile(r"(?:\b(?:https?|hxxps?|ftp)\s*:\s*/\s*/|\bwww\s*\.)\S*", re.I)
_EMAIL_RX = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
# any dotted token whose last label is 2+ letters: reuters.com, bbc.co.uk, foo.gov, blackout.network, news.sky.com/path
_DOMAIN_RX = re.compile(r"(?<![\w@#])(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,62})\.)+[A-Za-z][A-Za-z0-9-]{1,62}\b(?:/[^\s]*)?")
_TLD_TAIL = re.compile(r"\.(?:%s)$" % _TLDS, re.I)
_SPACED_DOT = re.compile(r"\b([A-Za-z0-9-]{2,})\s*(?:\[\.\]|\(\.\)|\[dot\]|\(dot\)|\s\.\s)\s*(%s)\b" % _TLDS, re.I)   # obfuscated "foo [.] com"


def _domain_or_boundary(m):
    tok = m.group(0)
    labels = tok.split("/")[0].split(".")
    last = labels[-1]
    # "said.The" / "Blackout.Network": two words glued at a sentence break, not a link. Split them so X cannot autolink anything.
    if len(labels) == 2 and "/" not in tok and re.fullmatch(r"[A-Z][a-z]+", last) and not _TLD_TAIL.search("." + last):
        return labels[0] + ". " + last
    return " "                                          # a real domain or anything domain-shaped: drop it entirely


def sanitize(t):
    """Remove every URL, www., e-mail and bare domain; strip @mentions, emoji and control characters. Idempotent.

    The sign-off line "Live updates at blackout.network" is preserved when present, so a full post can be
    sanitized without dropping the one allowed domain.
    """
    raw = unicodedata.normalize("NFKC", html.unescape(str(t or "")))
    sign = ""
    body = raw
    if raw.rstrip().endswith(SIGNOFF):
        body = raw.rstrip()[:-len(SIGNOFF)].rstrip()
        sign = SIGNOFF
    t = body
    t = re.sub(r"[\u200B-\u200F\u2060\uFEFF]", "", t)                         # zero-width characters can hide a domain
    t = re.sub(r"<[^>]+>", " ", t)
    for _ in range(3):
        t2 = _URL_RX.sub(" ", t)
        t2 = _EMAIL_RX.sub(" ", t2)
        t2 = _SPACED_DOT.sub(" ", t2)
        t2 = re.sub(r"\b(?:[A-Za-z]\.){2,}", lambda m: m.group(0).replace(".", ""), t2)      # U.S. -> US, U.K. -> UK
        t2 = _DOMAIN_RX.sub(_domain_or_boundary, t2)
        if t2 == t: break
        t = t2
    t = re.sub(r"(?<!\w)@(\w)", r"\1", t)                                    # no @mentions
    t = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]", "", t)
    t = re.sub(r"[ \t]+([,.;:!?])", r"\1", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\(\s*\)", "", t)
    out = "\n".join(l.strip() for l in t.split("\n")).strip()
    return f"{out}\n\n{sign}" if sign else out


def has_link(t):
    """True when the text still holds anything X could bill as a link.

    The sign-off "Live updates at blackout.network" is ignored: that one line is the allowed brand URL.
    The same domain anywhere else in the post still counts as a link.
    """
    s = unicodedata.normalize("NFKC", AT.without_signoff(t))
    return bool(_URL_RX.search(s) or _EMAIL_RX.search(s) or _SPACED_DOT.search(s) or _DOMAIN_RX.search(s)
                or "blackout.network" in s.lower() or re.search(r"\b[a-z0-9-]+\.(?:%s)\b" % _TLDS, s, re.I))


def x_len(t):
    """X's weighted length: most Latin text counts 1, CJK / emoji and other wide characters count 2."""
    n = 0
    for ch in str(t):
        o = ord(ch)
        n += 1 if (o <= 4351 or 8192 <= o <= 8205 or 8208 <= o <= 8223 or 8242 <= o <= 8247) else 2
    return n


_CASH_ANY = re.compile(r"(?<![\w$])\$([A-Za-z]{1,6})(?:[._][A-Za-z]{1,2})?(?![\w])")     # X's own cashtag shape ($100 is not one)


def text_ok(t, max_chars):
    """No link, fits, signed off; 5-8 tags in total (5-7 hashtags, or 4-7 plus the ONE $CASHTAG X's self-serve API allows)."""
    if not t or has_link(t) or x_len(t) > max_chars or AT.has_attribution(t) or AT.has_image_filler(t): return False
    if not t.rstrip().endswith(SIGNOFF): return False
    try:   # Dec 4 2026 (Matt pt481u): every post is English; a story whose English is not ready is never posted in its source language
        import wire_translate as _WTR
        if not _WTR.english_ok(t): return False
    except Exception: pass
    tags = re.findall(r"(?<!\w)#[A-Za-z][A-Za-z0-9]*", t)
    raw = {m.group(0) for m in _CASH_ANY.finditer(t)}
    cash = {c.upper() for c in raw}
    if len(cash) > 1: return False                                   # X self-serve API: at most ONE cashtag per post (else 403)
    if raw and not all(re.fullmatch(r"\$[A-Z]{1,6}", c) for c in raw): return False
    return 5 <= len(tags) + len(cash) <= 8 and len(tags) <= 7 and len(tags) >= (4 if cash else 5)


# ------------------------------------------------------------------ text building
_POST_JUNK = [re.compile(r"\s*The post .*$", re.S), re.compile(r"\s*appeared first on .*$", re.S | re.I),
              re.compile(r"\s*(?:Read more|Continue reading|Click here)\b.*$", re.I | re.S), re.compile(r"\[(?:\u2026|\.\.\.)\]")]


def clean(t):
    t = sanitize(t)
    for rx in _POST_JUNK: t = rx.sub("", t)
    t = AT.sanitize_post_text(t)
    return re.sub(r"\s+", " ", t).strip(" \t-\u2013\u2014|:,")


def sentences(t):
    """Whole sentences only: a trailing fragment cut with an ellipsis by the feed is dropped."""
    t = clean(t)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'\u201C])", t)
    out = [p.strip() for p in parts if p.strip()]
    if out and (out[-1].endswith("\u2026") or out[-1].endswith("...") or not re.search(r"[.!?\"'\u201D]$", out[-1])):
        if len(out) > 1: out = out[:-1]
        else: out = [re.sub(r"(?:\u2026|\.\.\.)$", "", out[0]).rstrip(" ,;:") + "."]
    return out


def _sentence(h):
    h = clean(h)
    h = re.sub(r"\s+[-\u2013\u2014]\s+(?=[A-Z][\w .'&]{1,40}$)", ", says ", h) if re.search(r"\s[-\u2013\u2014]\s+(?:Senator|Minister|Police|Official|Report)\w*$", h) else h
    return h if re.search(r"[.!?]$", h) else h + "."


def outlet_names(it):
    out = []
    for s in (it.get("src") or [])[:6]:
        n = clean(s)
        if n and not has_link(n) and n.lower() not in {o.lower() for o in out}: out.append(n)
    return out



# ------------------------------------------------------------------ official NWS / hazard alerts (Matt t458u)
_NWS_ISSUED_RX = re.compile(
    r"^(.+?)\s+issued\s+(.+?)(?:\s+until\s+(.+?))?(?:\s+by\s+NWS\b.*)?$", re.I)
_UNTIL_RX = re.compile(
    r"\buntil\s+(\d{1,2}:\d{2}\s*[AP]M(?:\s+[A-Z]{2,4})?|\d{1,2}\s*[AP]M(?:\s+[A-Z]{2,4})?|"
    r"[A-Z][a-z]{2,8}\s+\d{1,2}\s+at\s+\d{1,2}(?::\d{2})?\s*[AP]M(?:\s+[A-Z]{2,4})?)", re.I)
_ALERT_EVENT_RX = re.compile(
    r"\b((?:Severe\s+|Flash\s+|Coastal\s+|Special\s+|Excessive\s+|Extreme\s+|Dense\s+|High\s+|Heavy\s+|Red\s+)?"
    r"(?:Thunderstorm|Tornado|Flood|Blizzard|Hurricane|Typhoon|Tropical\s+Storm|Winter\s+Storm|Ice\s+Storm|"
    r"Fire\s+Weather|Red\s+Flag|Heat|Wind|Tsunami|Storm\s+Surge|Marine|Snow|Freezing\s+Spray|Fog|Frost|Freeze|"
    r"Gale|Cyclone|Dust\s+Storm|Ashfall|Avalanche|Rip\s+Current|Storm)s?"
    r"(?:\s+Warning|\s+Watch|\s+Advisory|\s+Statement)?)\b", re.I)
_HAIL_SIZE_RX = re.compile(
    r"\b((?:\d+(?:\.\d+)?(?:\s*(?:to|-)\s*\d+(?:\.\d+)?)?\s*(?:inch|in)\.?\s+hail)|"
    r"(?:pea|marble|dime|nickel|quarter|half[\s-]?dollar|golf[\s-]?ball|ping[\s-]?pong|walnut|"
    r"hen[\s-]?egg|tennis[\s-]?ball|baseball|tea[\s-]?cup|grapefruit|softball)"
    r"(?:\s+to\s+[a-z][\w-]*)?[\s-]+size\s+hail)\b", re.I)
_WIND_RX = re.compile(
    r"\b(\d{2,3}\s*(?:to\s*|-)\s*\d{2,3}\s*mph|\d{2,3}\s*mph)(?:\s+wind\s+gusts?|\s+winds?|\s+gusts?)?", re.I)
_HAZARD_EMOJI = (
    (re.compile(r"\btornado\b", re.I), "\U0001F32A\uFE0F"),
    (re.compile(r"\b(?:hurricane|typhoon|tropical\s+storm|cyclone|storm\s+surge)\b", re.I), "\U0001F300"),
    (re.compile(r"\b(?:flash\s+flood|flood|tsunami|coastal\s+flood)\b", re.I), "\U0001F30A"),
    (re.compile(r"\b(?:blizzard|winter\s+storm|ice\s+storm|heavy\s+snow|winter\s+weather|freeze|frost|freezing)\b", re.I), "\u2744\uFE0F"),
    (re.compile(r"\b(?:red\s+flag|\bwildfire\b|fire\s+weather|\bfire\s+warning\b)\b", re.I), "\U0001F525"),
    (re.compile(r"\b(?:excessive\s+heat|heat\s+advisory|heat\s+warning)\b", re.I), "\U0001F321\uFE0F"),
    (re.compile(r"\b(?:high\s+wind|extreme\s+wind)\b", re.I), "\U0001F4A8"),
)
_DEFAULT_ALERT_EMOJI = "\u26A0\uFE0F"


def is_official_alert(it):
    """True for NWS-style warning/watch/advisory posts (weather and hazard).

    A headline that merely contains the word "issued" (e.g. a space-weather news story) is not an official alert.
    """
    h = str(it.get("h") or "").strip()
    k = str(it.get("k") or "").lower()
    named = bool(re.search(r"\b(?:Warning|Watch|Advisory|Statement)\b", h, re.I))
    official = bool(re.search(r"\bby\s+NWS\b|\bNational Weather Service\b|\bNWS\b", h, re.I))
    if official and named:
        return True
    if k in ("weather", "hazard") and named:
        return True
    return False


def alert_event(it):
    h = str(it.get("h") or "").strip()
    m = _NWS_ISSUED_RX.match(h)
    ev = m.group(1).strip() if m else ""
    if not ev:
        m2 = _ALERT_EVENT_RX.search(h)
        ev = m2.group(1).strip() if m2 else ""
    ev = re.sub(r"\s+", " ", ev)
    if ev and not re.search(r"\b(?:Warning|Watch|Advisory|Statement)\b", ev, re.I):
        ev = ev + " Warning" if re.search(r"\bWarning\b", h, re.I) else ev
    return ev.upper() if ev else (CATS.get(it.get("k"), "HAZARD ALERT"))


def alert_emoji(event):
    for rx, emo in _HAZARD_EMOJI:
        if rx.search(event or ""):
            return emo
    return _DEFAULT_ALERT_EMOJI


def alert_place(it):
    """'Jasper & Tyler, TX' from a coverage label like 'Jasper, TX; Tyler, TX'."""
    loc = str(it.get("loc") or "").strip()
    cities, states = [], []
    try:
        import location_tags as LT
    except Exception:
        LT = None
    for chunk in re.split(r"[;]", loc):
        bits = [clean(b) for b in re.split(r"[/,]", chunk) if clean(b)]
        for b in bits:
            if re.fullmatch(r"(?:USA|US|United States|U\.S\.A\.?)", b, re.I):
                continue
            adm = None
            if LT and (re.fullmatch(r"[A-Z]{2}", b) or re.fullmatch(r"D\.?C\.?", b, re.I)):
                adm = LT.expand_admin(b, allow_ambiguous=True)
                if adm:
                    code = b if re.fullmatch(r"[A-Z]{2}", b) else next((c for c, tag in LT.US_STATES.items() if tag == adm), b)
                    if code not in states:
                        states.append(code)
                    continue
            if LT:
                adm = LT.expand_admin(b, allow_ambiguous=True)
                if adm and b.lower() in {adm.lower(), *(k.lower() for k, v in {**LT.US_STATES, **LT.CA_PROVINCES}.items() if v == adm)}:
                    code = next((c for c, tag in LT.US_STATES.items() if tag == adm), b)
                    if code not in states:
                        states.append(code)
                    continue
            if b and b not in cities:
                cities.append(b)
    if not cities:
        return place_label(it)
    st = states[0] if states else ""
    if len(cities) == 1:
        return f"{cities[0]}, {st}" if st else cities[0]
    if len(cities) == 2:
        return f"{cities[0]} & {cities[1]}, {st}" if st else f"{cities[0]} & {cities[1]}"
    shown = f"{cities[0]}, {cities[1]} & {cities[2]}"
    if len(cities) > 3:
        shown = f"{cities[0]}, {cities[1]} & {len(cities) - 2} others"
    return f"{shown}, {st}" if st else shown


def alert_until(it):
    blob = " ".join(str(it.get(k) or "") for k in ("h", "s", "d"))
    m = _NWS_ISSUED_RX.match(str(it.get("h") or "").strip())
    if m and m.group(3):
        return re.sub(r"\s+", " ", m.group(3)).strip()
    m = _UNTIL_RX.search(blob)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else ""


def alert_hazard_facts(it):
    """Wind speeds / hail size only when they appear in the NWS text. Never invented."""
    src = " ".join(str(it.get(k) or "") for k in ("h", "s", "d"))
    facts = []
    mw = _WIND_RX.search(src)
    if mw:
        w = re.sub(r"\s+", " ", mw.group(0)).strip()
        if not re.search(r"wind", w, re.I):
            w = w + " winds"
        facts.append(w)
    elif re.search(r"\bdamaging winds?\b", src, re.I):
        facts.append("damaging winds")
    mh = _HAIL_SIZE_RX.search(src)
    if mh:
        facts.append(re.sub(r"\s+", " ", mh.group(0)).strip())
    elif re.search(r"\bhail\b", src, re.I):
        facts.append("hail")
    return facts


def alert_template_body(it):
    """At most two short sentences: until-when, then only hazard details present in the alert text."""
    sents = []
    until = alert_until(it)
    place = alert_place(it)
    ev = alert_event(it)
    if until:
        sents.append(f"In effect until {until}.")
    elif place:
        sents.append(f"A {ev.title()} is in effect for {place}.")
    else:
        sents.append(f"A {ev.title()} is in effect.")
    facts = alert_hazard_facts(it)
    if facts:
        phrase = " and ".join(facts)
        phrase = phrase[0].upper() + phrase[1:]
        if not phrase.endswith("."):
            phrase += "."
        sents.append(phrase)
    return sents[:2]


def alert_header(it):
    ev = alert_event(it)
    emo = alert_emoji(ev)
    loc = alert_place(it)
    return f"{emo} {ev} \u2014 {loc}" if loc else f"{emo} {ev}"


def place_label(it):
    loc = clean(it.get("loc") or "")
    if not loc or loc.lower() in ("global", "not listed", "none", "unknown", "worldwide"): return ""
    if len(loc) > 42:
        parts = [p.strip() for p in loc.split(",") if p.strip()]
        loc = ", ".join(parts[-2:]) if len(parts) >= 2 else ""
        if len(loc) > 42: loc = parts[-1] if parts and len(parts[-1]) <= 42 else ""
    return loc


def header(it):
    if is_official_alert(it):
        return alert_header(it)
    head = CATS.get(it.get("k"), "DEVELOPING STORY")
    loc = place_label(it)
    return f"{head} \u2014 {loc}" if loc else head


def _guard_ok(tag, place=False):
    """Matt's hard hashtag guard (t119u-t121u): single words or allowlisted two-word compounds, <= 18 chars. Never #WesternUSArcticOffshore.
    Location tags may also be legal 2-word city names / XxxCounty compounds (Matt t340u-t342u)."""
    body = (tag or "").lstrip("#")
    try:
        import x_tag_guard as XG
        if XG.ok_tag(body):
            return True
        if place:
            return bool(XG.ok_place_tag(body))
        return False
    except Exception:
        return 2 <= len(body) <= 18


def _finance():
    try:
        import finance_tags as FT
        return FT
    except Exception:
        return None


def tag_plan(it, entities=(), llm_tags=(), llm_cashtag=None):
    """(tags, n_required). Finance / crypto stories (Matt pt320u-pt321u, any category) get the finance plan merged in front of the
    story tags: coin hashtags + its one $TICKER + #Crypto #CryptoNews #Cryptocurrency, or company / bank tag + $TICKER + granular
    market tags. The first n_required tokens are never trimmed. Everything else: the unchanged 5-7 story tags, n_required 0."""
    base = _base_hashtags(it, entities)
    FT = _finance()
    if not FT: return base, 0
    try:
        fin = FT.plan(it.get("h") or "", " ".join(str(it.get(k) or "") for k in ("s", "d")), it.get("k") or "", llm_tags, llm_cashtag)
        if not fin: return base, 0
        frag = set()                                                      # "#Santa" from "Santa Clara": a half place name, never a tag
        for part in re.split(r"[,/]", str(it.get("loc") or "")):
            w = re.findall(r"[A-Za-z]+", part)
            if len(w) >= 2: frag |= {"#" + x.lower() for x in w}
        base = [t for t in base if t.lower() not in frag]
        tags, n_req = FT.merge(fin, base)
        try:
            import location_tags as LT
            tags = LT.ensure_location_tags(tags, it.get("loc") or "", it.get("h") or "",
                                           " ".join(str(it.get(k) or "") for k in ("s", "d")), keep=n_req, max_hashtags=7)
        except Exception:
            pass
        place = set()
        try:
            import location_tags as LT
            place = {("#" + t).lower() for t in LT.extract(it.get("loc") or "", it.get("h") or "", " ".join(str(it.get(k) or "") for k in ("s", "d")))}
        except Exception:
            pass
        tags = [t for t in tags if (t.startswith("$") and re.fullmatch(r"\$[A-Z]{1,6}", t)) or (t.startswith("#") and _guard_ok(t, place=t.lower() in place))]
        if sum(1 for t in tags if t.startswith("#")) < 4: return base, 0
        return tags, min(n_req, len(tags))
    except Exception as ex:
        _log(f"finance tags skipped: {type(ex).__name__}")
        return base, 0


def hashtags(it, entities=(), llm_tags=(), llm_cashtag=None):
    return tag_plan(it, entities, llm_tags, llm_cashtag)[0]


def _base_hashtags(it, entities=()):
    """5 to 7 tags, location -> subject -> people / orgs -> viral SEO (wire_tags order), validated + hard-guarded, no duplicates."""
    try:
        import wire_tags as WT
        base = [t for t in (it.get("tg") or []) if isinstance(t, str)]
        if len(base) < 5:
            base = WT.build(it.get("h") or "", (it.get("d") or "") or (it.get("s") or ""), it.get("k") or "", it.get("loc") or "", it.get("g") or "")
        valid, pascal = WT.valid, WT.pascal
    except Exception:
        base = list(it.get("tg") or [])
        valid = lambda t: bool(re.fullmatch(r"#[A-Za-z][A-Za-z0-9]{1,29}", t or ""))
        pascal = lambda s: "".join(w[:1].upper() + w[1:] for w in re.findall(r"[A-Za-z0-9]+", s or ""))
    place = set()
    try:
        import location_tags as LT
        place = {("#" + t).lower() for t in LT.extract(it.get("loc") or "", it.get("h") or "", " ".join(str(it.get(k) or "") for k in ("s", "d")))}
    except Exception:
        LT = None
    out, seen, dropped = [], set(), 0
    for t in base:
        t = "#" + str(t).lstrip("#")
        ok = _guard_ok(t, place=t.lower() in place)
        if valid(t) and ok and t.lower() not in seen and not has_link(t[1:].replace("_", " ")):
            seen.add(t.lower()); out.append(t)
        elif valid(t) and not ok: dropped += 1
    # Always inject City, full State/Province, Country, and every discussed place (Matt t340u-t342u).
    # Covers the case where stored tg / a zone label dropped #Colorado from "Pueblo, CO".
    if LT is not None:
        out = LT.ensure_location_tags(out, it.get("loc") or "", it.get("h") or "",
                                      " ".join(str(it.get(k) or "") for k in ("s", "d")), max_hashtags=7)
        seen = {t.lower() for t in out}
        place = {("#" + t).lower() for t in LT.extract(it.get("loc") or "", it.get("h") or "", " ".join(str(it.get(k) or "") for k in ("s", "d")))}
    else:
        # fallback: previous rebuild from the place string + named cities in the copy
        if dropped:
            blob = " ".join(x for x in (place_label(it), it.get("h") or "", it.get("s") or "", it.get("d") or "") if x)
            found, have = [], set()
            def add(tag):
                if tag and tag.lower() not in have: have.add(tag.lower()); found.append(tag)
            for m in re.finditer(r"\b(?:in|near|at)\s+([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})?)\b", blob):
                add(X._place_tag(m.group(1)))
            for tag in X.place_hashtags(place_label(it) or "", 3):
                add(tag)
            if len(found) > 3:
                found = [x for x in found if x.lower() != "usa"] or found
            locs = ["#" + x for x in found[:3]]
            out = [x for x in locs if x.lower() not in seen and not seen.add(x.lower())] + out
    out = [t for t in out if t.startswith("#") and t.lower() not in {"#latest", "#listed", "#notlisted"}]
    seen = {t.lower() for t in out}
    for e in list(entities)[:2]:                          # named people / orgs the model found in the story (grounded below)
        t = "#" + (pascal(e) or "")
        if valid(t) and _guard_ok(t) and t.lower() not in seen and len(out) < 7:
            seen.add(t.lower()); out.insert(max(1, len(out) - 1), t)
    for t in ("#BreakingNews", "#WorldNews", "#News", "#Alert", "#Headlines"):
        if len(out) >= 5: break
        if t.lower() not in seen: seen.add(t.lower()); out.append(t)
    return out[:7]


def assemble(head, body, tags):
    body = _CASH_ANY.sub(lambda m: m.group(0)[1:], body or "")       # the post's ONE cashtag lives in the tag line, never in the copy
    return f"{head}\n\n{body}\n\n{' '.join(tags)}\n\n{SIGNOFF}"


def fit(head, body_sents, tags, max_chars, keep=0):
    """Drop write-up sentences from the end, then hashtags (never below 5, never one of the first `keep` required finance tokens),
    until the post fits. None when even that fails."""
    sents, tg = list(body_sents), list(tags)
    while True:
        t = assemble(head, " ".join(sents), tg)
        if x_len(t) <= max_chars: return t
        if len(sents) > 1: sents.pop(); continue
        if len(tg) > max(5, keep):
            if keep: tg.pop(-1)                              # finance plan: optional tags are already in priority order
            else: tg.pop(-2 if len(tg) > 1 else -1)
            continue
        s = sents[0] if sents else ""
        room = max_chars - (x_len(t) - x_len(s)) - 1
        if room < 40: return None
        cut = s[:room]; sp = cut.rfind(" ")
        cut = (cut[:sp] if sp > 30 else cut).rstrip(" ,;:-\u2013\u2014")
        return assemble(head, cut + "\u2026", tg)


def template_body(it):
    """Deterministic write-up from the Wire fields only: the headline as a sentence, then whole summary sentences, then the outlet."""
    out = [_sentence(AT.own_voice(it.get("h") or ""))]
    seen = set(re.findall(r"[a-z0-9]+", out[0].lower()))
    for fld in ("d", "s"):
        for s in sentences(it.get(fld) or ""):
            w = set(re.findall(r"[a-z0-9]+", s.lower()))
            if len(s) < 25 or (w and len(w & seen) / len(w) > 0.6): continue
            if re.fullmatch(r"[\w .,'&-]{0,60}(?:\u00b7|via)[\w .,'&-]*\.?", s): continue          # "India · via The Hindu"
            out.append(s if re.search(r"[.!?]$", s) else s + "."); seen |= w
            if len(out) >= 4: break
        if len(out) >= 4: break
    return [s for s in out if s and s != "."]


# ------------------------------------------------------------------ xAI write-up
_SYS = ("You write viral, scroll-stopping, factual alert posts for BLACKOUT.NETWORK, a global threat-monitoring news wire. Goal: maximum "
        "engagement, clicks, shares and curiosity, while staying 100% truthful. Use ONLY facts stated in the STORY fields the user sends: "
        "never add names, numbers, dates, places, causes or quotes that are not there, never speculate. Write {n} complete sentences (at most "
        "{chars} characters in total). REWRITE EVERYTHING IN OUR OWN VOICE: never copy the story headline or any summary sentence word for word; say it fresh in sharp, urgent, original breaking-news language, same facts. Sentence 1 is the HOOK: the single most dramatic confirmed fact, number or escalation, stated plainly "
        "and with energy, no wire boilerplate, no 'reports say'. Then unpack what happened, exactly where (name every city, the full state or "
        "province, never a 2-letter abbreviation like CO or AK; write Colorado, Alaska; the country, and every other location the story "
        "names), who is involved, the key numbers and casualties, why it matters right now, and what is escalating or could unfold next as "
        "far as the story itself says. Short punchy sentences that read well on a phone. Keep the substance; do not pad, restate the same fact, or add generic filler. WE ARE THE SOURCE: state facts directly as our own "
        "reporting. NEVER name or hint at any news outlet, wire service, agency feed, website, social platform or account as the source "
        "(never credit ANY source, outlet, agency, official or person: no 'according to ...', 'per ...', 'citing ...', 'told ...', 'reports from ...', 'reported by ...', 'via ...', 'on Bluesky/Telegram/X', no outlet names). Never mention images, photos, cards, illustrations, screenshots, AI-generated visuals, or write any disclaimer about what is shown (no 'above is an AI image', 'image is illustrative', 'artist's impression', 'authentic photos', 'screenshot added sharpness'). Always name "
        "countries by their name in the copy (write Russia and Ukraine, not only 'Russian'). Plain text only: no "
        "hashtags, no emoji, no @mentions, no URLs, no website or domain names (never write anything like name.com), no headline, no "
        "category label, no sign-off, no $ cashtags in the body (write company or coin names). Location hashtags (city, the full "
        "state or province, country, and every place named in the story) are attached by the system, never invent a 2-letter state "
        "tag like #CO; Pueblo, CO becomes #Pueblo #Colorado #USA. If, and only if, the story is about "
        "cryptocurrency, stocks, banks, a company's shares, the Fed or central banks, rates, inflation, bonds, commodities, housing or "
        "any other finance topic, also give the granular hashtags real people type into X search to find it: the specific coin, company, "
        "bank or asset by name (#Bitcoin, #Ethereum, #Nvidia, #JPMorgan, #FederalReserve, #Gold) and the exact angle (#Earnings, "
        "#InterestRates, #Inflation, #OilPrices, #HousingMarket, #CryptoHack, #BankRun), single words or standard two-word CamelCase "
        "only, never generic filler; and the single most important $TICKER cashtag for the coin, company, bank, ETF or index proxy "
        "named in the story ($BTC, $ETH, $SOL, $AAPL, $NVDA, $JPM, $BAC, $SPY, $GLD), uppercase, only when it is unambiguous (never a "
        "dollar amount). Otherwise leave both empty. Answer with ONLY a JSON object: {{\"body\": \"<the sentences>\", \"entities\": "
        "[\"<up to 2 public figures or organisations named in the story, exactly as written there>\"], \"hashtags\": [\"<0 to 4 "
        "finance search hashtags>\"], \"cashtag\": \"<one $TICKER or empty>\"}}")


def _xai_today(st):
    day = et_day(time.time())
    x = st.setdefault("xai", {})
    if x.get("day") != day: x.clear(); x.update(day=day, usd=0.0, calls=0, fails=0)
    return x


def call_xai(messages, model, timeout=40, opener=None):
    """(content, usd). Raises on any error. The key comes from the environment and is never logged."""
    key = (os.environ.get("XAI_API_KEY") or "").strip()
    if not key: raise RuntimeError("no xAI key")
    body = {"model": model, "messages": messages, "temperature": 0.2, "max_tokens": 450, "reasoning_effort": "none",
            "response_format": {"type": "json_object"}}
    req = urllib.request.Request(XAI_API + "/chat/completions", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json", "User-Agent": "blackout-wire-x/1.0"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=timeout) as r: d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"xAI HTTP {e.code}")
    u = d.get("usage") or {}
    if u.get("cost_in_usd_ticks") is not None: usd = float(u["cost_in_usd_ticks"]) / 1e10
    else: usd = int(u.get("prompt_tokens") or 0) * PRICE_IN / 1e6 + int(u.get("completion_tokens") or 0) * PRICE_OUT / 1e6
    return d["choices"][0]["message"]["content"], usd


def _numbers(s):
    return {re.sub(r"[,\s]", "", n).lstrip("0") or "0" for n in re.findall(r"\d[\d,]*(?:\.\d+)?", s or "")}


_WORDNUM = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
            "dozen": "12", "hundred": "100", "thousand": "1000"}


def grounded(body, it):
    """Every number in the write-up is in the story data, and the write-up carries no link or hashtag."""
    src = " ".join(str(it.get(k) or "") for k in ("h", "s", "d", "loc", "t", "fs")) + " " + " ".join(it.get("src") or [])
    have = _numbers(src) | {v for w, v in _WORDNUM.items() if re.search(r"\b%s\b" % w, src, re.I)}
    have |= {str(int(it.get("n") or 0))}
    if not _numbers(body) <= have: return False
    return not has_link(body) and "#" not in body and "@" not in body


def ai_body(it, budget, c, st, opener=None):
    """(sentences, entities) from grok-4.3, or None (use the template). Never raises."""
    if not c["ai"] or not xai_key_set(): return None
    x = _xai_today(st)
    if x.get("usd", 0.0) >= c["xai_max_usd"]: return None
    n = "3 to 4" if budget >= 330 else ("2 to 3" if budget >= 200 else ("2" if budget >= 150 else "1 or 2"))
    story = {"category": LABELS.get(it.get("k"), "News"), "headline": clean(it.get("h")), "summary": clean(it.get("s")),
             "details": clean(it.get("d")), "place": clean(it.get("loc")), "confirmations": int(it.get("n") or 0), "first_seen_utc": it.get("fs") or it.get("t")}
    msgs = [{"role": "system", "content": _SYS.format(n=n, chars=max(80, budget))},
            {"role": "user", "content": "STORY: " + json.dumps(story, ensure_ascii=False)}]
    try:
        content, usd = call_xai(msgs, c["model"], opener=opener)
        x["usd"] = round(x.get("usd", 0.0) + usd, 6); x["calls"] = x.get("calls", 0) + 1
        m = re.search(r"\{.*\}", content or "", re.S)
        j = json.loads(m.group(0)) if m else {}
        body = clean(j.get("body") or "")
        if AT.has_attribution(body) or AT.has_image_filler(body): body = clean(AT.sanitize_post_text(body))
        if not body or len(body) < 40 or not grounded(body, it):
            x["fails"] = x.get("fails", 0) + 1; return None
        srcs = " ".join(str(it.get(k) or "") for k in ("h", "s", "d")).lower()
        ents = [clean(e) for e in (j.get("entities") or []) if isinstance(e, str) and clean(e) and clean(e).lower() in srcs][:2]
        ltags = [str(t) for t in (j.get("hashtags") or []) if isinstance(t, str)][:4] if isinstance(j.get("hashtags"), list) else []
        lcash = j.get("cashtag") if isinstance(j.get("cashtag"), str) else None
        AI_EXTRA[id(it)] = (ltags, lcash)
        return [s for s in re.split(r"(?<=[.!?])\s+", body) if s], ents
    except Exception as ex:
        x["fails"] = x.get("fails", 0) + 1; STATUS["last_error"] = f"xai: {type(ex).__name__}"[:200]
        return None


def compose(it, c, st, max_chars=None, opener=None):
    """(text, how) for one Wire item: how is 'ai' or 'template'. text is None when nothing safe could be built.

    Official NWS / hazard alerts use a tight deterministic template (headline + at most two short sentences)
    and always fit in 280 characters. They never go through the model, so wind/hail details cannot be invented.
    """
    max_chars = max_chars or c["max_chars"]
    if is_official_alert(it):
        max_chars = min(max_chars, SHORT_LIMIT)
        head = header(it)                    # keep the single hazard emoji; do not run sanitize() on it
        tags_plain, keep_plain = tag_plan(it)
        t = fit(head, alert_template_body(it), tags_plain, max_chars, keep_plain)
        if t and text_ok(t, max_chars):
            return t, "template"
        return None, "none"
    head = clean(header(it)); tags_plain, keep_plain = tag_plan(it)
    fixed = x_len(assemble(head, "", tags_plain))
    budget = min(max_chars - fixed, 520)
    AI_EXTRA.pop(id(it), None)
    got = ai_body(it, budget, c, st, opener=opener) if budget >= 60 else None
    if got:
        sents, ents = got
        ltags, lcash = AI_EXTRA.pop(id(it), ((), None))
        tags_ai, keep_ai = tag_plan(it, ents, ltags, lcash)
        t = fit(head, sents, tags_ai, max_chars, keep_ai)
        if t and text_ok(t, max_chars): return t, "ai"
    t = fit(head, template_body(it), tags_plain, max_chars, keep_plain)
    if t and text_ok(t, max_chars): return t, "template"
    return None, "none"


# ------------------------------------------------------------------ state, dedupe
def et_day(ts):
    return X.to_et(datetime.fromtimestamp(ts, timezone.utc)).strftime("%Y-%m-%d")


def load_state(path):
    try:
        with open(path) as f: s = json.load(f)
        if isinstance(s, dict) and isinstance(s.get("keys"), dict): return s
    except (OSError, ValueError):
        pass
    return None


def save_state(path, s):
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w") as f: json.dump(s, f)
        os.replace(tmp, path)
    except OSError as ex:
        _log(f"cannot save state: {ex}")


def new_state():
    return {"v": 1, "seeded": False, "keys": {}, "posts": [], "xai": {}, "fails": {}}


def norm_link(u):
    u = str(u or "").strip().lower()
    u = re.sub(r"^[a-z]+://", "", u); u = re.sub(r"^www\.", "", u)
    u = u.split("#")[0].split("?")[0]
    return u.rstrip("/")


def norm_head(h):
    toks = re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", str(h or "")).encode("ascii", "ignore").decode().lower())
    return " ".join(toks)


def head_hash(h):
    return hashlib.sha1(norm_head(h).encode()).hexdigest()[:16]


def keys_of(it):
    ks = ["i:" + str(it.get("id") or "")] if it.get("id") else []
    if it.get("h"): ks.append("h:" + head_hash(it["h"]))
    for l in (it.get("l") or [])[:8]:
        u = norm_link((l or {}).get("u") if isinstance(l, dict) else l)
        if u: ks.append("u:" + hashlib.sha1(u.encode()).hexdigest()[:16])
    return ks


_STOP = set("a an the of in on at to for and or by with from as is are was were be been after over into amid says said new".split())


def _toks(h):
    return {w for w in norm_head(h).split() if len(w) > 2 and w not in _STOP}


def is_similar(it, st, now):
    a = _toks(it.get("h"))
    if len(a) < 3: return False
    for p in st.get("posts", []):
        if now - p.get("ts", 0) > SIMILAR_WINDOW_S or p.get("status") not in ("posted", "pending", "unknown", "dry"): continue
        b = set(p.get("toks") or [])
        if b and len(a & b) / len(a | b) >= 0.6: return True
    return False


def remember(st, it, status, now):
    for k in keys_of(it): st["keys"][k] = int(now)
    rec = {"id": it.get("id"), "k": it.get("k"), "r": it.get("r"), "ts": int(now), "status": status, "toks": sorted(_toks(it.get("h")))}
    if status in ("posted", "pending", "unknown", "dry"): st["posts"].append(rec)
    return rec


def prune(st, now):
    cut = now - KEEP_S
    st["keys"] = {k: v for k, v in st["keys"].items() if v >= cut}
    st["posts"] = [p for p in st["posts"] if p.get("ts", 0) >= cut]


def sent_today(st, now):
    d = et_day(now)
    return sum(1 for p in st["posts"] if p.get("status") in ("posted", "pending", "unknown") and et_day(p["ts"]) == d)


def sent_last_hour(st, now):
    return sum(1 for p in st["posts"] if p.get("status") in ("posted", "pending", "unknown") and now - p["ts"] < 3600)


def last_post_ts(st):
    ts = [p["ts"] for p in st["posts"] if p.get("status") in ("posted", "pending", "unknown")]
    return max(ts) if ts else 0


# ------------------------------------------------------------------ the Wire
def _iso_ts(v):
    try: return datetime.strptime(str(v)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError): return None


def fetch_wire(c, requests):
    """Live Wire items at or above the rank floor (deduped by id). Raises when the Wire cannot be read at all."""
    sevs = ["hi"] if c["min_rank"] >= 7 else (["mid", "hi"] if c["min_rank"] >= 4 else [""])
    items, seen, ok = [], set(), 0
    for sev in sevs:
        qs = {"limit": 200, "time": 1, "cats": ",".join(c["cats"])}
        if sev: qs["sev"] = sev
        r = requests.get(c["node"] + "/api/wire_tl?" + urllib.parse.urlencode(qs), headers={"User-Agent": UA, "Accept": "application/json"}, timeout=60)
        if r.status_code != 200: continue
        ok += 1
        for it in (r.json().get("items") or []):
            if isinstance(it, dict) and it.get("id") and it["id"] not in seen:
                seen.add(it["id"]); items.append(it)
    if not ok: raise RuntimeError("wire unreachable")
    return items


def eligible(it, c):
    try: r = int(it.get("r") or 0)
    except (TypeError, ValueError): r = 0
    if not (it.get("k") in c["cats"] and it.get("k") not in EXCLUDED and r >= c["min_rank"]):
        return False
    try:    # Dec 3 2026 (Matt t442u): a game / music-licensing / film / celebrity story is never posted to X, even if an old row slipped through
        import wire_qa_gate as QG
        if QG.entertainment_reason(it.get("h") or it.get("title") or ""): return False
    except Exception:
        pass
    try:    # Dec 4 2026 (Matt t527u/t528u): wire-service press releases and promo copy are never posted
        import wire_block as WB
        if WB.press_release_reason(it.get("h") or it.get("title") or "", " ".join(str(it.get(k) or "") for k in ("d", "s")), it.get("src"), it.get("l")): return False
    except Exception:
        pass
    return True


# ------------------------------------------------------------------ one poll
def poll_once(requests=None, env=None, now=None, items=None, opener=None):
    out = {"posted": [], "dry": [], "skipped": 0, "seeded": 0, "waiting": 0, "error": None}
    try:
        if requests is None: import requests
        c = cfg(env); now = time.time() if now is None else now
        kind, cr = creds(env)
        live = bool(kind) and not c["dry_run"]
        STATUS.update(mode=("live-" + kind) if live else ("dry-run-no-creds" if not kind else "dry-run"), creds=kind or "none",
                      min_rank=c["min_rank"], max_per_day=c["max_per_day"], max_chars=c["max_chars"], xai_key=xai_key_set(env))
        st = load_state(c["state"]) or new_state()
        if items is None: items = fetch_wire(c, requests)
        if not st.get("seeded"):
            for it in items:
                for k in keys_of(it): st["keys"][k] = int(now)
            st["seeded"] = True; st["seeded_at"] = int(now); save_state(c["state"], st)
            out["seeded"] = len(items); STATUS.update(seeded=True, seed_count=len(items))
            _log(f"first boot: seeded {len(items)} live Wire stories as already seen; nothing posted (no backlog)")
            return out
        STATUS["seeded"] = True
        try:    # Dec 4 2026 (t459u): once the rank 7+ poster is live, it is the only X voice; this poster stands down (no backlog later)
            import x7_poster
            if x7_poster.x7_live(env):
                for it in items:
                    if eligible(it, c) and not any(k in st["keys"] for k in keys_of(it)): remember(st, it, "x7", now)
                save_state(c["state"], st); STATUS["mode"] = "deferred-to-x7"; out["deferred"] = True
                return out
        except Exception:
            pass
        cand = []
        for it in items:
            if not eligible(it, c): continue
            if any(k in st["keys"] for k in keys_of(it)): continue
            fs = _iso_ts(it.get("fs") or it.get("t"))
            if fs is None or (now - fs) / 60.0 > c["max_age_min"] or fs - now > 3600:
                remember(st, it, "stale", now); out["skipped"] += 1; continue
            if len(clean(it.get("h") or "")) < 20:
                remember(st, it, "short", now); out["skipped"] += 1; continue
            if is_similar(it, st, now):
                remember(st, it, "dup", now); out["skipped"] += 1; continue
            cand.append((-int(it.get("r") or 0), -fs, it))
        cand.sort(key=lambda x: (x[0], x[1]))
        n_poll = 0
        for _, _, it in cand:
            if n_poll >= c["max_per_poll"] or sent_today(st, now) >= c["max_per_day"] or sent_last_hour(st, now) >= c["max_per_hour"]:
                out["waiting"] += 1; continue                      # not recorded: it posts later while it is still fresh
            if live and now - last_post_ts(st) < c["min_gap_s"]:
                out["waiting"] += 1; continue
            text, how = compose(it, c, st, opener=opener)
            if not text:
                remember(st, it, "badtext", now); out["skipped"] += 1; _log(f"refusing {it.get('id')}: no text passed the checks"); continue
            STATUS["ai_writeups" if how == "ai" else "template_writeups"] += 1
            if not live:
                _log(f"DRY RUN ({STATUS['mode']}) would post {it.get('id')} [{it.get('k')} r{it.get('r')}] {how} card {it.get('k')} #{pick_card(st, it['k'])[0] + 1}/{card_count(it['k'])}:\n{text}")
                remember(st, it, "dry", now); out["dry"].append(text); STATUS["dry_run_logged"] += 1; n_poll += 1
                continue
            rec = remember(st, it, "pending", now)
            save_state(c["state"], st)                             # write-ahead: a crash after this point can never re-post
            try:
                ci, cn = pick_card(st, it["k"])
                mid = X.upload_image(requests, kind, cr, sub_card_path(it, c["image_dir"]) or card_path(it["k"], c["image_dir"], ci))
                try:
                    pid = X.create_post(requests, kind, cr, text, mid)
                except X.Failed as ex:
                    if x_len(text) <= SHORT_LIMIT: raise
                    short, how = compose(it, c, st, max_chars=SHORT_LIMIT, opener=opener)    # long post refused, nothing exists: one short retry
                    if not short: raise
                    _log(f"long text refused ({str(ex)[:80]}); retrying {it.get('id')} at <= 280")
                    text = short; pid = X.create_post(requests, kind, cr, text, mid)
                rec.update(status="posted", post_id=pid, ts=int(now), card=ci + 1)
                advance_card(st, it["k"], ci, cn)                  # persisted: restarts continue the per-category rotation
                out["posted"].append(pid); STATUS["posted"] += 1; n_poll += 1
                STATUS["last_post_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
                _log(f"posted {it.get('id')} [{it.get('k')} r{it.get('r')}] {how} card {ci + 1}/{cn} -> post {pid}")
            except X.Ambiguous as ex:
                advance_card(st, it["k"], ci, cn)
                rec["status"] = "unknown"; STATUS["errors"] += 1; STATUS["last_error"] = f"create: {ex}"[:200]; n_poll += 1
                _log(f"create-post outcome unknown for {it.get('id')} ({ex}); not retrying so it cannot double post")
            except X.Failed as ex:
                fk = "i:" + str(it.get("id")); fails = st.setdefault("fails", {}); fails[fk] = fails.get(fk, 0) + 1
                if fails[fk] < 3:                                  # definite failure, no post exists: forget it so a later poll retries
                    st["posts"].remove(rec)
                    for k in keys_of(it): st["keys"].pop(k, None)
                else:
                    rec["status"] = "failed_final"
                STATUS["errors"] += 1; STATUS["last_error"] = str(ex)[:200]; _log(f"failed {it.get('id')}: {str(ex)[:200]}")
            save_state(c["state"], st)
        STATUS["posted_today"] = sent_today(st, now); STATUS["skipped"] += out["skipped"]
        STATUS["xai_usd_today"] = round(_xai_today(st).get("usd", 0.0), 4)
        prune(st, now); save_state(c["state"], st)
    except Exception as ex:
        out["error"] = f"{type(ex).__name__}: {ex}"[:300]; STATUS["errors"] += 1; STATUS["last_error"] = out["error"]
        _log("poll error " + out["error"])
    return out


def loop():
    time.sleep(40)
    c = cfg(); kind, _ = creds()
    ok, bad = check_cards(c["image_dir"])
    STATUS.update(enabled=c["enabled"], creds=kind or "none", xai_key=xai_key_set(), min_rank=c["min_rank"], max_per_day=c["max_per_day"],
                  max_chars=c["max_chars"], cards_loaded=sum(v[3] for v in ok.values()), cards_ok=not bad,
                  card_categories=len(ok), cards_per_category={k: v[3] for k, v in ok.items()}, cards_full_set=full_set(ok, bad)[0],
                  mode=("live-" + kind) if (kind and not c["dry_run"]) else "dry-run")
    _log(f"init enabled={c['enabled']} creds={kind or 'none'} -> {'LIVE' if (kind and not c['dry_run']) else 'DRY RUN (no posts)'} "
         f"min_rank={c['min_rank']} max_per_day={c['max_per_day']} max_per_hour={c['max_per_hour']} min_gap_s={int(c['min_gap_s'])} "
         f"max_chars={c['max_chars']} poll={c['poll_s']}s model={c['model']} xai_key={'set' if xai_key_set() else 'missing'} "
         f"xai_max_usd_day={c['xai_max_usd']:.2f} cats={len(c['cats'])} excluded={','.join(EXCLUDED)}")
    nxt = (load_state(c["state"]) or {}).get("card_idx") or {}
    _log(f"cards ready: {rotation_summary(ok)} ({len(ok)}/{len(CATS)} categories ok) at {CARD_PX}x{CARD_PX}, max bytes "
         f"{max(v[2] for v in ok.values()) if ok else 0}" + (f"; problems: {bad}" if bad else ""))
    fs, short = full_set(ok, bad)
    _log(f"cards verified: full set {len(CATS)}x{CARDS_PER_CAT}={len(CATS) * CARDS_PER_CAT} OK" if fs else
         f"cards WARNING: not a full {len(CATS)}x{CARDS_PER_CAT} set, short categories: {','.join(short) or 'none'}"
         + (f"; problems: {bad}" if bad else "") + " (posting continues with the cards that loaded)")
    _log("cards per category: " + " ".join(f"{k}={v[3]}(next #{int(nxt.get(k) or 0) % v[3] + 1})" for k, v in ok.items()))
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
        threading.Thread(target=loop, name="wire-x-poster", daemon=True).start()
    except Exception as ex:
        _log(f"could not start: {ex}")


def status():
    return dict(STATUS)
