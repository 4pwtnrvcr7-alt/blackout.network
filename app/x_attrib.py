"""Shared X-poster copy rules (Matt t384u: "I don't want sources listed here. We are the source.").

strip_attribution(text): remove every outside outlet / wire / social-platform attribution from post copy and tidy what is left, so no
dangling comma, "and" or double period survives. has_attribution(text): True when strip_attribution would change the text.
Pure functions, no I/O, idempotent."""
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
            for rx, rep in _PATTERNS: ln = rx.sub(rep, ln)
            if ln == before: break
        lines.append(_tidy(ln) if ln.strip() else "")
    return "\n".join(lines).strip()


def has_attribution(text):
    t = str(text or "")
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
