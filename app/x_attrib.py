"""Shared X-poster copy rules (Matt t384u: "I don't want sources listed here. We are the source.").

strip_attribution(text): remove every outside outlet / wire / social-platform attribution from post copy and tidy what is left, so no
dangling comma, "and" or double period survives. has_attribution(text): True when strip_attribution would change the text.
strip_image_filler(text) / sanitize_post_text(text): drop canned image/AI/card disclaimer lines ("Above is an ai image to suggest
what they saw.", "image is illustrative", "100% authentic photos, above screenshot added sharpness only.", etc.) and then strip
attribution. gate(text) runs sanitize_post_text on every post just before publish. Pure functions, no I/O, idempotent."""
import re

_KNOWN = [
    "Associated Press", "Reuters", "AFP", "AP News", "AP", "BBC News", "BBC", "CNN", "Al Jazeera", "Al Arabiya", "Ukrinform", "Noel Reports",
    "NewsNation", "Kyiv Independent", "Kyiv Post", "Ukrainska Pravda", "Ukrayinska Pravda", "TASS", "RIA Novosti", "Interfax", "Xinhua", "CGTN", "Bloomberg",
    "Fox News", "NBC News", "NBC", "CBS News", "CBS", "ABC News", "NPR", "PBS", "The Guardian", "Guardian", "New York Times", "NY Times", "NYT",
    "Washington Post", "Wall Street Journal", "WSJ", "Financial Times", "Sky News", "Deutsche Welle", "DW", "France 24", "Euronews", "Anadolu",
    "Anadolu Agency", "Times of Israel", "Haaretz", "Jerusalem Post", "Ynet", "Meduza", "Politico", "Axios", "Newsweek", "Daily Mail", "Telegraph",
    "The Independent", "CNBC", "MarketWatch", "Yahoo Finance", "Forbes", "Business Insider", "CoinDesk", "Cointelegraph", "The Block", "Decrypt",
    "Defense One", "Military Times", "Stars and Stripes", "The Hill", "Breaking Defense", "The War Zone", "Liveuamap", "ISW", "OSINT", "Bellingcat",
    "Kyodo", "NHK", "Yonhap", "Straits Times", "South China Morning Post", "SCMP", "Hindustan Times", "Times of India", "Dawn", "Jerusalem Post",
    "Middle East Eye", "Press TV", "IRNA", "Tasnim", "Fars", "WAFA", "Sputnik", "RT", "Mediazona", "Ukrainian Pravda", "Suspilne", "Radio Free Europe",
    "RFE/RL", "Voice of America", "VOA", "UPI", "Newsmax", "OAN", "Breitbart", "Daily Wire", "Gateway Pundit", "InfoWars", "Zerohedge", "ZeroHedge",
]
_SUFFIX = r"(?:News|Reports?|Times|Post|Herald|Tribune|Gazette|Press|Wire|Daily|Journal|Monitor|Observer|Chronicle|Review|Express|Mirror|Today|Insider|Online)"
_PLAT = r"(?:Bluesky|Telegram|Twitter|X|Reddit|Facebook|Mastodon|Threads|TikTok|Truth Social|YouTube|Instagram|Substack)"
_KNOWN_RX = "|".join(re.escape(k) for k in sorted(set(_KNOWN), key=len, reverse=True))
_O = rf"(?:(?:{_KNOWN_RX})|(?:[A-Z][\w'\u2019&-]*\s+){{0,3}}{_SUFFIX})(?![\w])"
_L = rf"(?:[Tt]he\s+)?{_O}(?:\s*(?:,\s*(?:and\s+)?|\s+and\s+|\s*&\s*|\s*/\s*)(?:the\s+)?{_O})*(?:\s+(?:on|via|from)\s+{_PLAT}\b)?"
_VERBS = r"(?:according to|as reported by|as reported in|as per|reported by|reports? (?:from|by|in)|reporting (?:from|by)|citing|cited by|citing reports? (?:from|by)|per|via|courtesy of|h/t|hat tip)"
_NB = r"(?<![#\w@$])"

_G = r"[A-Z][\w'\u2019&-]*(?:\s+[A-Z][\w'\u2019&-]*){0,3}"
_GL = rf"{_G}(?:\s*(?:,\s*(?:and\s+)?|\s+and\s+|\s*&\s*){_G})*(?:\s+(?:on|via)\s+{_PLAT}\b)?"
_PATTERNS = [
    # any "on Bluesky / on Telegram ..." (X and YouTube are left alone: "on X" is ambiguous)
    (re.compile(r"(?:\s*,?\s*(?:reported|reports|posted|posts|wrote|said|shared|claimed|seen|published))?\s*,?\s+(?:on|via)\s+(?:Bluesky|Telegram|Twitter|Reddit|Facebook|Mastodon|TikTok|Truth Social|Instagram|Threads|Substack)\b"), ""),
    # "(according to) reports from/by <any Capitalised names>" - whoever they are
    (re.compile(rf"^\s*(?:according to\s+)?reports?\s+(?:from|by)\s+{_GL}\s*[,:]\s*", re.I), ""),
    (re.compile(rf"\s*[,;]?\s*{_NB}(?:according to\s+|as\s+)?(?:reports?|coverage|posts?)\s+(?:from|by)\s+{_GL}"), ""),
    # "(Source: ...)" / "Source: ..." / "Sources: ..."
    (re.compile(r"\(?\s*\bSources?\s*:\s*[^)\n]*\)?", re.I), ""),
    # leading "According to reports from A, B and C on Bluesky, <clause>"
    (re.compile(rf"^\s*(?:{_VERBS}\s+(?:reports?\s+(?:from|by|in)\s+)?){_L}\s*[,:]\s*", re.I), ""),
    # ", according to (reports from) A, B and C on Bluesky" anywhere -> dropped
    (re.compile(rf"\s*[,;\u2013\u2014-]?\s*{_NB}(?:{_VERBS})\s+(?:reports?\s+(?:from|by|in)\s+)?(?:the\s+)?{_L}", re.I), ""),
    # "Reuters reported that ..." / "AP said ..." at the start of a sentence
    (re.compile(rf"(?:(?<=[.!?]\s)|^){_L}\s+(?:reports?|reported|says|said|writes|wrote|confirms|confirmed|claims|claimed)\s+(?:that\s+)?"), ""),
    # ", Reuters reported." / ", AP says" trailing
    (re.compile(rf"\s*,\s*{_L}\s+(?:reports?|reported|says|said|writes|wrote)\b(?:\s+that)?\s*(?=[.!?]|$)"), ""),
    # "reported on Bluesky" / "posted on Telegram" / "said on X"
    (re.compile(rf"\s*,?\s*{_NB}(?:reported|reports|posted|posts|wrote|said|shared|claimed|seen|circulating|published)\s+(?:on|via|by users on)\s+{_PLAT}\b(?:\s+by\s+\w+)?"), ""),
    # headline suffix " - Reuters" / " | BBC News" / "(Reuters)"
    (re.compile(rf"\s*[-\u2013\u2014|]\s*{_L}\s*$"), ""),
    (re.compile(rf"\s*\(\s*{_L}\s*\)"), ""),
    (re.compile(rf"\s*,\s*{_L}\s*(?=[.!?]?$)"), ""),
    # dateline "KYIV (Reuters) -" handled above; "Reuters:" lead
    (re.compile(rf"^\s*{_L}\s*:\s+"), ""),
]

# ---- Dec 3 2026 (Matt t417u: "No sources ever here. No credit here. Ever. Site only."): UNCONDITIONAL credit stripping.
# Whoever is named after according to / per / via / reported by / citing / told / obtained by is removed, known outlet or not, official or not.
_CV = (r"(?:according to|as reported by|as reported in|as reported on|as per|first reported by|reported by|reported in|reporting by|"
       r"citing (?:(?:local|news|media|unnamed|anonymous|official|early|initial) )*(?:reports?|sources?|officials?|media)|citing(?=\s+(?-i:[A-Z0-9@]))|cited by|courtesy of|h/t|hat tip|per|via|obtained by|exclusively obtained by|confirmed to|confirmed by|"
       r"(?:an? |the |one )?(?:\w+ ){0,2}(?:sources?|officials?|spokespe\w+|witness(?:es)?) (?:told|said to|speaking to)|told|telling|speaking to|"
       r"in an interview with|in a statement to|said in a statement to)")
_CONT_OK = re.compile(r"^(?:and|or|but|&)\b", re.I)


def _drop_clause(m):
    """', according to X, Y and Z.' -> '' ; ', according to X, after a chase ...' -> ', after a chase ...' (credit ends where a lowercase clause starts)."""
    tail = m.group("tail")
    segs = re.split(r",\s*", tail)
    for i in range(1, len(segs)):
        w = segs[i]
        if w[:1].islower() and not _CONT_OK.match(w) and not re.match(r"(?:the|an?)\s+[A-Z]", w):
            return ", " + ", ".join(segs[i:])
    return ""


_UNCOND = [
    # leading "According to X, <clause>" / "Per X: <clause>" -> clause (credit runs to the first comma/colon)
    (re.compile(rf"^\s*(?i:{_CV})\s+[^,:\n]+?\s*[,:]\s*"), ""),
    # ", according to X[.]" anywhere after a comma / dash / semicolon (credit to the sentence end, or to a following lowercase clause)
    (re.compile(rf"\s*[,;\u2013\u2014-]\s*(?i:{_CV})\s+(?P<tail>(?:[^.!?\n]|\.(?=\w))*)"), _drop_clause),
    # "... charged per Reuters in ..." / "via @handle" with no comma: verb + capitalised name / handle only
    (re.compile(r"\s+(?:per|via|(?:as )?reported by|h/t|obtained by)\s+(?:@\w+|(?:the\s+)?[A-Z0-9][\w'&.\u2019-]*(?:\s+(?:and\s+)?[A-Z0-9][\w'&.\u2019-]*){0,4})"), ""),
    (re.compile(r"\s+(?i:according to)\s+(?:@\w+|(?:the\s+)?[A-Z0-9][\w'&.\u2019-]*(?:\s+(?:and\s+)?[A-Z0-9][\w'&.\u2019-]*){0,4})(?=\s*[,.;!?]|$)"), ""),
    # "according to local reports" etc. with no comma before it
    (re.compile(r"\s+(?i:according to)\s+(?:(?:local|news|media|initial|early|unconfirmed|social media|online|eyewitness|state|national|foreign|international)\s+)*(?:reports?|media|outlets|coverage|posts|accounts|news)\b"), ""),
    # trailing " - WESH 2" / " | Fox 35" / " — @handle": digit-bearing call signs or handles only (header lines like "CRIME — Ohio, USA" stay intact)
    (re.compile(r"\s+[\u2014\u2013|-]\s+(?:@\w+|[A-Z][\w'&]*\s+\d+(?:\s+[A-Z][\w'&]*)?|[A-Z]{3,6}\s+\d+)\s*$"), ""),
    # trailing "(AP)" / "(WESH 2)" / "(@handle)" / "(Reuters)": all-caps / digit / handle / known outlet in parentheses
    (re.compile(rf"\s*\(\s*(?:@\w+|[A-Z]{{3,6}}(?:\s+[A-Z0-9][\w'&-]*){{0,2}}|[A-Z][\w'&-]*\s+\d+|{_O})\s*\)\s*(?=[.!?]?$)"), ""),
    # ", the South China Morning Post has learned." / ", Reuters has reported."
    (re.compile(rf"\s*,\s*(?:the\s+)?(?:{_L}|{_GL})\s+has\s+(?:learned|reported|found|confirmed|disclosed)\b", re.I), ""),
    # leftover sentence that is only a "Via <outlet or agency> ..." credit stump
    (re.compile(rf"(?:(?<=[.!?])\s+|^)(?i:via)\s+(?:the\s+)?(?:{_L}|[A-Z][A-Za-z0-9.&/-]{{1,30}}(?:\s+[A-Za-z][A-Za-z0-9.&/-]{{0,20}}){{0,5}})\s*[.,;]?\s*$"), ""),
]


def _tidy(t):
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"([,;:])\s*([.!?])", r"\2", t)                        # ", ." -> "."
    t = re.sub(r"[,;:]\s*$", ".", t.strip())
    t = re.sub(r"\b(?:and|or|but|with|by|from|on|in|to|of|the)\s*([.!?])\s*$", r"\1", t, flags=re.I)
    t = re.sub(r"\.{2,}(?!\.)", ".", t)
    t = re.sub(r"([.!?])\s*\.", r"\1", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    # capitalise the first letter of every sentence a removal exposed
    t = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), t)
    return t.strip(" ,;")


def strip_attribution(text):
    t = str(text or "")
    if not t.strip(): return t.strip()
    lines = []
    for ln in t.split("\n"):
        if not ln.strip() or ln.lstrip().startswith(("#", "$")):
            lines.append(ln); continue
        for _ in range(3):
            before = ln
            for rx, rep in _UNCOND + _PATTERNS: ln = rx.sub(rep, ln)
            if ln == before: break
        lines.append(_tidy(ln) if ln.strip() else "")
    return "\n".join(lines).strip()


_URLX = re.compile(r"https?://\S+")


def _mask_urls(text):
    """URLs are ours (one story link per post, checked by the poster); hide them from the wording rules so 'utm_source=' or sentence-casing never touch them."""
    urls = []
    def sub(m):
        urls.append(m.group(0)); return f"0zzurl{len(urls) - 1}zz0"
    return _URLX.sub(sub, str(text or "")), urls


def _unmask(text, urls):
    for i, u in enumerate(urls): text = re.sub(rf"(?i)0zzurl{i}zz0", lambda m, u=u: u, text)
    return text


def has_attribution(text):
    t = _mask_urls(text)[0]
    body = "\n".join(l for l in t.split("\n") if not l.lstrip().startswith(("#", "$")))
    return strip_attribution(body) != re.sub(r"[ \t]{2,}", " ", body).strip()


_LEAD = re.compile(r"^\s*(?:BREAKING(?: NEWS)?|WATCH|LIVE(?: UPDATES?)?|VIDEO|PHOTOS?|UPDATE|EXCLUSIVE|JUST IN|ALERT|OPINION|ANALYSIS|EXPLAINED|FACT CHECK)\s*[:\u2013\u2014|-]\s*", re.I)
_TRAIL = re.compile(r"\s*[:\u2013\u2014|-]\s*(?:what we know|live updates?|latest|video|photos?|watch|here'?s what (?:we know|to know|happened))\s*$", re.I)


def own_voice(headline):
    """Deterministic floor for the 'our own voice' rule: outlet suffix / prefix, 'BREAKING:'-style labels and clickbait tails removed,
    sentence case restored. The real rewrite is done by the model (wire) / rewrite_headline (ufo); this only guarantees nothing upstream-branded survives."""
    h = strip_attribution(str(headline or "").strip())
    for _ in range(2):
        h = _LEAD.sub("", h); h = _TRAIL.sub("", h)
    h = re.sub(r"\s+", " ", h).strip(" \t-\u2013\u2014|:,")
    if h.isupper() and len(h) > 12: h = h.capitalize()
    return (h[:1].upper() + h[1:]) if h else h


def norm_words(s):
    return re.findall(r"[a-z0-9]+", str(s or "").lower())


def is_verbatim(new, old):
    """True when `new` is the upstream headline (or a near copy: >= 90% of the words, same order-insensitive set)."""
    a, b = set(norm_words(new)), set(norm_words(old))
    return bool(a and b and len(a & b) / max(len(a), len(b)) >= 0.9)


# Image / card filler (Matt t456u, Dec 3 2026): never bolt a disclaimer about the attached card or an
# "AI image to suggest what they saw" / "authentic photos, above screenshot added sharpness only" line onto an X post.
_FILLER_HINT = re.compile(
    r"(?i)(?:"
    r"(?:above|below|here)\s+is\s+(?:an?\s+)?(?:ai[- ]?)?(?:generated\s+)?(?:image|illustration|graphic|rendering|artwork|picture|photo|screenshot)"
    r"|(?:the|this)\s+(?:image|illustration|graphic|photo|picture|rendering|artwork|screenshot)(?:\s+(?:above|below|here))?\s+is\b"
    r"|(?:image|illustration|graphic|photo|picture)\s+is\s+(?:illustrative|ai[- ]?generated|an?\s+artist'?s\s+impression)"
    r"|(?:this\s+is\s+)?(?:an?\s+)?ai[- ]?(?:generated\s+)?(?:image|illustration|graphic|rendering)\b"
    r"|ai[- ]?(?:generated\s+)?(?:image|illustration|graphic)\s+to\s+suggest"
    r"|to\s+suggest\s+what\s+they\s+saw"
    r"|for\s+illustration\s+(?:purposes\s+)?only"
    r"|artist'?s\s+(?:impression|rendition|rendering)"
    r"|not\s+a\s+(?:real\s+)?(?:photo|photograph)\s+of"
    r"|(?:image|photo|illustration)\s+(?:was\s+)?(?:generated|created)\s+(?:by|with|using)\s+ai"
    r"|100%\s+authentic\s+(?:photos?|images?|screenshots?)"
    r"|(?:photos?|images?|screenshots?)\s+(?:are|is)\s+(?:100%\s+)?authentic"
    r"|(?:above\s+)?screenshot(?:s)?\s+added\s+sharpness"
    r"|added\s+sharpness\s+only"
    r"|illustrative(?:\s+image|\s+only)?"
    r")"
)
_NEWSY_FILLER_OK = re.compile(
    r"(?i)\b(?:releases?|released|announc\w+|bans?|banned|guidelines?|policy|law|bill|investigat\w+|unveiled|published\s+a)\b"
)
SIGNOFF = "Live updates at blackout.network"
_SIGNOFF_LINE = SIGNOFF


def without_signoff(text):
    """Post body with the closing tagline removed, so link checks can allow blackout.network only there."""
    t = str(text or "").rstrip()
    if t.endswith(SIGNOFF):
        return t[:-len(SIGNOFF)].rstrip()
    return str(text or "")


def _is_filler_sentence(s):
    t = (s or "").strip().strip("\"\'“”")
    if not t or not _FILLER_HINT.search(t):
        return False
    low = t.lower()
    if _NEWSY_FILLER_OK.search(low) and not re.search(r"(?i)(?:above|below)\s+is\b|added\s+sharpness|to\s+suggest\s+what", low):
        return False
    return True


def _sentences(s):
    return [p.strip() for p in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])", s) if p.strip()] or ([s.strip()] if s.strip() else [])


def strip_image_filler(text):
    """Drop canned image / AI / screenshot / 'illustrative' disclaimer sentences. Leaves news about AI imagery intact."""
    t = str(text or "")
    if not t.strip():
        return t.strip()
    lines = []
    for ln in t.split("\n"):
        s = ln.strip()
        if not s:
            lines.append("")
            continue
        if s.startswith(("#", "$")) or s == _SIGNOFF_LINE:
            lines.append(s)
            continue
        keep = [p for p in _sentences(s) if not _is_filler_sentence(p)]
        lines.append(" ".join(keep) if keep else "")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def has_image_filler(text):
    body = "\n".join(l for l in str(text or "").split("\n") if not l.lstrip().startswith(("#", "$")) and l.strip() != _SIGNOFF_LINE)
    return any(_is_filler_sentence(p) for ln in body.split("\n") for p in _sentences(ln))


def sanitize_post_text(text):
    """Safety net for every X poster: strip image/AI filler lines, then any source attribution."""
    t = strip_image_filler(str(text or ""))
    t = strip_attribution(t)
    t = strip_image_filler(t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def gate(text):
    """Final gate run on the exact text of every X post right before it is published (all posters)."""
    t, urls = _mask_urls(text)
    return _unmask(sanitize_post_text(t), urls)


_LEAK = re.compile(r"\b(?:according to|as reported by|reported by|citing|via|obtained by|per)\s+(?:@|[A-Z0-9])|\b(?:sources?|officials?) told\b|\bconfirmed to\s+[A-Z]", re.S | re.I)


def leaks(text):
    """True when credit/attribution wording or image-filler copy is still present in the non-hashtag lines (the poster refuses to publish)."""
    body = "\n".join(l for l in _mask_urls(text)[0].split("\n") if not l.lstrip().startswith(("#", "$")))
    return bool(_LEAK.search(body)) or bool(re.search(r"\baccording to\b", body, re.I)) or has_image_filler(text)
