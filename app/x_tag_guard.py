"""Hard hashtag guard for Post on X (Matt t119u-t121u).

Rules:
- Always prefer clean single-word tags, <= 18 characters.
- Two-word CamelCase compounds ONLY if they are in COMPOUND_ALLOW.
- Never join 3+ words. Never emit a tag longer than 18 characters.
- Acronyms (CISA, USA, FBI, DC, HFS, NASA, NATO, UFO, UAP, …) are fine.
"""
from __future__ import annotations
import re

MAX_LEN = 18
# Standard, genuinely popular two-word X tags. Nothing else may be joined.
COMPOUND_ALLOW = {
    "BreakingNews", "PowerOutage", "NewYork", "LosAngeles", "SanFrancisco", "LasVegas",
    "WhiteHouse", "MiddleEast", "NorthKorea", "SouthKorea", "NewZealand", "SpaceWeather",
    "WallStreet", "RedSea", "SouthChina", "WestBank", "EastJerusalem", "GazaStrip", "WorldNews",
    "CyberAttack", "DataBreach", "ActiveShooter", "FlashFlood", "SevereWeather",
    "EarthquakeAlert", "WeatherAlert",
    # same-spirit standard place compounds (2 words, widely searched on X)
    "HongKong", "PuertoRico", "UnitedKingdom", "SouthAfrica", "SaudiArabia",
    "NewJersey", "NewMexico", "NewHampshire", "NewOrleans", "NewDelhi",
    "SanDiego", "SanAntonio", "SanJose", "TelAviv", "CapeTown", "SierraLeone",
    "SriLanka", "CostaRica", "ElSalvador", "BuenosAires",
    # US states / DC / territories and Canadian provinces (Matt t340u-t342u: always the full name, never CO/AK)
    "NorthCarolina", "NorthDakota", "SouthCarolina", "SouthDakota", "RhodeIsland", "WestVirginia",
    "AmericanSamoa", "USVirginIslands", "VirginIslands", "WashingtonDC",
    "BritishColumbia", "NewBrunswick", "NovaScotia", "PrinceEdwardIsland",
    "BajaCalifornia", "NuevoLeon", "QuintanaRoo", "SaoPaulo", "RioDeJaneiro",
    "NorthernIreland", "NewSouthWales", "WesternAustralia", "SouthAustralia",
    "DominicanRepublic", "BurkinaFaso", "IvoryCoast", "SouthSudan", "NorthMacedonia",
    "SaltLakeCity", "KansasCity", "MexicoCity", "SolomonIslands", "PapuaNewGuinea",
    "WesternSahara",
}
COMPOUND_ALLOW_L = {t.lower(): t for t in COMPOUND_ALLOW}

# Finance / crypto vocabulary people actually search on X (Matt pt320u-pt321u): legal even when it joins 2-3 words
# (#CryptoNews, #InterestRates, #BankOfAmerica, #GoldmanSachs). Still letters/digits only and <= 18 characters.
try:
    import finance_tags as _FT
    FINANCE_ALLOW_L = {t.lower(): t for t in _FT.FINANCE_TAG_ALLOW if len(t) <= MAX_LEN}
except Exception:                                          # never let a finance table problem break every poster
    _FT = None
    FINANCE_ALLOW_L = {}

# $CASHTAGS: uppercase $ + 1-6 letters ($BTC, $AAPL, $C). Never a dollar amount ($100, $5bn, US$500), never a domain.
CASHTAG_RX = re.compile(r"^\$[A-Z]{1,6}$")
CASHTAG_IN_TEXT = re.compile(r"(?<![\w$])\$([A-Za-z]{1,6})(?:[._][A-Za-z]{1,2})?(?![\w])")


def ok_cashtag(tok: str) -> bool:
    return bool(CASHTAG_RX.match(tok or ""))


def normalize_cashtag(tok: str) -> str | None:
    """'$btc' / 'BTC' / '$BTC' -> '$BTC'; None for '$100', '$BRK.B', 'reuters.com' or anything else."""
    s = str(tok or "").strip()
    if not s: return None
    s = "$" + s.lstrip("$").upper()
    return s if ok_cashtag(s) else None


def count_cashtags(text: str) -> int:
    """Distinct cashtags X would see in a post (X self-serve API allows at most ONE per post)."""
    return len({m.group(0).upper() for m in CASHTAG_IN_TEXT.finditer(str(text or ""))})

# Two-word phrases in running text that should become an allowlisted compound.
_PHRASE_TO_COMPOUND = {
    "breaking news": "BreakingNews", "power outage": "PowerOutage", "power cut": "PowerOutage",
    "new york": "NewYork", "los angeles": "LosAngeles", "san francisco": "SanFrancisco",
    "las vegas": "LasVegas", "white house": "WhiteHouse", "middle east": "MiddleEast",
    "north korea": "NorthKorea", "south korea": "SouthKorea", "new zealand": "NewZealand",
    "space weather": "SpaceWeather", "wall street": "WallStreet", "red sea": "RedSea",
    "south china": "SouthChina", "west bank": "WestBank", "east jerusalem": "EastJerusalem", "gaza strip": "GazaStrip",
    "world news": "WorldNews", "cyber attack": "CyberAttack", "cyberattack": "CyberAttack",
    "data breach": "DataBreach", "active shooter": "ActiveShooter", "flash flood": "FlashFlood",
    "severe weather": "SevereWeather", "weather alert": "WeatherAlert", "earthquake alert": "EarthquakeAlert", "hong kong": "HongKong", "puerto rico": "PuertoRico",
    "united kingdom": "UnitedKingdom", "south africa": "SouthAfrica", "saudi arabia": "SaudiArabia",
    "new jersey": "NewJersey", "new mexico": "NewMexico", "new hampshire": "NewHampshire",
    "new orleans": "NewOrleans", "new delhi": "NewDelhi", "san diego": "SanDiego",
    "san antonio": "SanAntonio", "san jose": "SanJose", "tel aviv": "TelAviv",
    "cape town": "CapeTown", "sri lanka": "SriLanka", "costa rica": "CostaRica",
    "el salvador": "ElSalvador", "buenos aires": "BuenosAires", "sierra leone": "SierraLeone",
    "north carolina": "NorthCarolina", "north dakota": "NorthDakota",
    "south carolina": "SouthCarolina", "south dakota": "SouthDakota",
    "rhode island": "RhodeIsland", "west virginia": "WestVirginia",
    "washington dc": "WashingtonDC", "washington d.c.": "WashingtonDC",
    "british columbia": "BritishColumbia", "new brunswick": "NewBrunswick",
    "nova scotia": "NovaScotia", "prince edward island": "PrinceEdwardIsland",
    "baja california": "BajaCalifornia", "salt lake city": "SaltLakeCity",
    "kansas city": "KansasCity", "mexico city": "MexicoCity",
    "american samoa": "AmericanSamoa", "papua new guinea": "PapuaNewGuinea",
}

_STOP = {
    "the", "a", "an", "in", "on", "at", "to", "for", "of", "and", "or", "with", "from",
    "after", "before", "during", "as", "by", "over", "under", "into", "onto", "out", "off",
    "about", "than", "then", "but", "if", "when", "while", "this", "that", "these", "those",
    "it", "its", "their", "his", "her", "our", "your", "was", "were", "been", "being",
    "has", "have", "had", "will", "would", "could", "should", "may", "might", "can",
    "is", "are", "be", "not", "no", "yes", "just", "also", "more", "most", "very",
    "two", "three", "four", "five", "six", "new", "old", "target", "flags", "flag",
}

_ACRO_OK = {
    "CISA", "USA", "US", "UK", "UAE", "FBI", "DOJ", "DHS", "CIA", "NSA", "NATO", "NASA",
    "NOAA", "NWS", "FEMA", "WHO", "UN", "CDC", "FDA", "SEC", "OFAC", "FDIC", "EPA",
    "FAA", "NTSB", "USGS", "EMSC", "UFO", "UAP", "HFS", "CVE", "ICE", "DUI", "NYC",
    "DC", "LA", "SF", "EU", "ISIS", "Hamas", "IDF", "UNICEF", "INTERPOL", "OPEC",
    "COVID", "H5N1", "MPOX", "CNN", "BBC", "NPR", "AP", "FinCEN",
}

ALWAYS_BAN = {
    "truecrime", "truecrimepodcast", "crimejunkie", "dateline", "podcast",
    "clickbait", "gossip", "viral", "drama", "tea", "shocking", "unbelievable",
    "watchthis", "mustwatch", "breakingbad", "crimewatch",
    "latest",                                          # generic lowercase filler (Matt pt314u: never #latest / #Latest)
}

_CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z]|[0-9]|$)|[A-Z][a-z]+|[a-z]+|[0-9]+")


def camel_words(tag: str) -> list[str]:
    s = (tag or "").lstrip("#")
    if not s:
        return []
    if re.fullmatch(r"H\d+N\d+", s, re.I) or (s.isupper() and s.isalnum() and 2 <= len(s) <= 6):
        return [s]
    return _CAMEL.findall(s) or [s]


def is_compound_camel(tag: str) -> bool:
    """True when the tag joins 2+ capitalized words (PowerOutage, MelaniaTrump)."""
    words = camel_words(tag)
    if len(words) < 2:
        return False
    # all-caps acronyms and ids are a single token
    s = (tag or "").lstrip("#")
    if s.isupper() and s.isalnum():
        return False
    return True


def _place_compound_ok(s: str, words: list[str] | None = None) -> bool:
    """True for allowlisted place compounds, XxxCounty / XxxParish / XxxBorough, or 2-word LandmarkRidge names."""
    s = (s or "").lstrip("#")
    if not s or len(s) > MAX_LEN:
        return False
    if s.lower() in COMPOUND_ALLOW_L:
        return True
    words = words if words is not None else camel_words(s)
    if not (2 <= len(words) <= 3):
        return False
    last = words[-1].lower()
    if last in {"county", "parish", "borough"}:
        return True
    if len(words) == 2 and last in {"ridge", "range", "valley", "peak", "mountain", "island", "basin", "plateau", "state"}:
        return True
    return False


def allowed_compound(tag: str) -> bool:
    s = (tag or "").lstrip("#")
    return s.lower() in COMPOUND_ALLOW_L or _place_compound_ok(s)


def ok_place_tag(tag: str) -> bool:
    """Location tags may be 2-word city names (DatuPiang) that ok_tag would otherwise reject."""
    s = (tag or "").lstrip("#")
    if ok_tag(s):
        return True
    try:
        import location_tags as LT
        return bool(LT._legal(s))
    except Exception:
        return False


def ensure_location_tags(tags, label="", title="", body="", keep=0, max_hashtags=7):
    """Deterministic post-processor: inject City, full State/Province, Country, and every discussed place."""
    try:
        import location_tags as LT
        return LT.ensure_location_tags(tags, label, title, body, keep=keep, max_hashtags=max_hashtags)
    except Exception:
        return list(tags or [])


def ok_tag(tag: str) -> bool:
    """Hard acceptance test for one hashtag (with or without leading #)."""
    s = (tag or "").lstrip("#")
    if not s or not s.isalnum() or s.isdigit():
        return False
    if len(s) < 2 or len(s) > MAX_LEN:
        return False
    if s.lower() in ALWAYS_BAN:
        return False
    if s.lower() in FINANCE_ALLOW_L:                       # curated finance tags: exact canonical spelling only
        return s == FINANCE_ALLOW_L[s.lower()]
    words = camel_words(s)
    if _place_compound_ok(s, words):
        return s[0].isupper()
    if len(words) >= 3:                                    # never a smashed zone/agency slug (#WesternUSArcticOffshore)
        return False
    # clean CamelCase / proper capitalization: start with a capital, or a known all-caps acronym. Never #latest.
    if not s[0].isupper():
        return False
    if s.lower() in {a.lower() for a in _ACRO_OK}:
        return True
    if len(words) == 2 and s.lower() not in COMPOUND_ALLOW_L:
        return False
    return True


def normalize_one(tag: str) -> str | None:
    """Return a single legal tag (no #) or None. Does not split."""
    s = re.sub(r"[^A-Za-z0-9]", "", (tag or "").lstrip("#"))
    if not s:
        return None
    if s.lower() in ALWAYS_BAN:
        return None
    # canonicalize allowlisted compounds
    if s.lower() in FINANCE_ALLOW_L:
        s = FINANCE_ALLOW_L[s.lower()]
    elif s.lower() in COMPOUND_ALLOW_L:
        s = COMPOUND_ALLOW_L[s.lower()]
    elif s.isupper() and s in _ACRO_OK:
        pass
    elif s.isupper() and 2 <= len(s) <= 5:
        pass
    else:
        s = s[0].upper() + s[1:]
    return s if ok_tag(s) else None


def explode(tag_or_phrase: str) -> list[str]:
    """Turn a raw tag or a phrase into zero or more legal single/allowlisted tags.

    Never returns a 3+ word join or an unlisted two-word mashup.
    """
    raw = (tag_or_phrase or "").strip().lstrip("#")
    if not raw:
        return []
    # Only treat as a single token when the input had no spaces/punctuation.
    # "Christmas tree" must not collapse to the illegal mashup #Christmastree.
    compact = re.sub(r"[^A-Za-z0-9]", "", raw)
    if compact.lower() in FINANCE_ALLOW_L and compact == raw.replace("#", ""):
        return [FINANCE_ALLOW_L[compact.lower()]]
    if compact == raw.replace("#","") and ok_tag(compact):
        n = normalize_one(compact)
        return [n] if n else []
    # allowlisted phrase (with spaces or CamelCase)
    key = re.sub(r"[^a-z0-9]+", " ", raw.lower()).strip()
    if key in _PHRASE_TO_COMPOUND:
        t = _PHRASE_TO_COMPOUND[key]
        return [t]
    if compact.lower() in COMPOUND_ALLOW_L:
        return [COMPOUND_ALLOW_L[compact.lower()]]
    words = re.findall(r"[A-Za-z0-9]+", raw)
    # Split an unlisted CamelCase mashup (#MelaniaTrump, #ChristmasTree) into its words.
    if len(words) <= 1 and compact:
        cw = camel_words(compact)
        if len(cw) >= 2:
            words = cw
    if not words:
        words = camel_words(compact) if compact else []
    # 2-word allowlist from the words themselves
    if len(words) == 2:
        joined = words[0] + words[1][0].upper() + words[1][1:] if words[1] else words[0]
        # also try New+York style
        cand = "".join(w[:1].upper() + w[1:] for w in words)
        if cand.lower() in COMPOUND_ALLOW_L:
            return [COMPOUND_ALLOW_L[cand.lower()]]
    out = []
    seen = set()
    for w in words:
        if w.lower() in _STOP:
            continue
        n = normalize_one(w)
        if not n:
            continue
        k = n.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(n)
    return out


def phrases_in(text: str) -> list[str]:
    """Allowlisted two-word phrases found in running text, in order."""
    if not text:
        return []
    low = " " + re.sub(r"[^a-z0-9]+", " ", text.lower()) + " "
    out = []
    seen = set()
    for phrase, tag in _PHRASE_TO_COMPOUND.items():
        if " " + phrase + " " in low and tag.lower() not in seen:
            seen.add(tag.lower())
            out.append(tag)
    return out


def pad_five(tags: list[str], fillers: list[str] | None = None) -> list[str]:
    """Return exactly 5 legal unique tags, padding from fillers then a safe fallback."""
    out = []
    seen = set()
    def add(t):
        for n in explode(t):
            k = n.lower()
            if k in seen or not ok_tag(n):
                continue
            seen.add(k)
            out.append(n)
            if len(out) >= 5:
                return True
        return False
    for t in tags or []:
        if add(t):
            return out[:5]
    for t in (fillers or []):
        if add(t):
            return out[:5]
    for t in ("News", "Alert", "Security", "Weather", "Crime", "Police", "World", "Safety"):
        if add(t):
            return out[:5]
    return out[:5]


def assert_legal(tags: list[str]) -> None:
    for t in tags:
        if not ok_tag(t):
            raise AssertionError("illegal hashtag: %r" % t)
    if len(tags) < 5:
        raise AssertionError("need 5 hashtags, got %s" % tags)
