"""Display and Share-to-X headline cleanup (display only; scanner data untouched).

Strips bracketed agency region codes like [Sea] and [Land], zero-width and other
format Unicode, and leading source-agency prefixes (INGV:, JMA:, …). Renders
telegraphic quake titles as clean English using only places the source already
gave — never invents a country, coast, or city.
"""
import re
import unicodedata

# Leading "AGENCY:" prefixes on feed titles. Same names as x_share.SOURCE_FEEDS.
_SOURCE_FEEDS = (
    "INGV", "JMA", "EMSC", "USGS", "GFZ", "GDACS", "GEOFON", "HANS", "IODA",
    "PTWC", "FDSN", "NEIC", "GCMT", "IRIS", "CESMD", "GeoNet", "GEONET",
    "LastQuake", "MeteoAlarm", "Meteoalarm", "BMKG", "PHIVOLCS", "PAGASA",
    "SWPC", "SDO", "SOHO", "EONET", "PAGER",
)
_AGENCY_PREFIX = re.compile(
    r"^(?:" + "|".join(sorted(map(re.escape, _SOURCE_FEEDS), key=len, reverse=True)) + r")\s*:\s*",
    re.I,
)

# USGS / EMSC / INGV region tags, and any trailing [Word] region code (no colon).
_REGION_CODE = re.compile(
    r"\s*\[(?:Sea|Land|Ocean|Inland|Coast|Coastal|Lake|Ground|Air|IntSea|TerrSea|Region)\]",
    re.I,
)
_TRAIL_REGION = re.compile(r"\s*\[[A-Za-z]{2,16}\]\s*$")
_SEA_MARK = re.compile(r"\[Sea\]", re.I)

_INTENSITY = re.compile(
    r",?\s*(?:max(?:imum)?\s+)?(?:seismic\s+)?intensity\s+\d+\s*$",
    re.I,
)

_QUAKE = re.compile(
    r"^M\s*(?P<mag>\d+(?:\.\d+)?)\s+(?P<kind>earthquakes?|quakes?)\b\s*(?P<rest>.*)$",
    re.I,
)

_ADJ_SEA = re.compile(r"^(?:the\s+)?adjacent\s+sea\s+of\s+(.+)$", re.I)
_OFF_COAST = re.compile(
    r"^off\s+(?:the\s+)?(?:(?P<dir>east|west|north|south)\s+)?coast\s+of\s+(?:the\s+)?(?P<place>.+)$",
    re.I,
)
_OF_DIR = re.compile(
    r"^(?P<dir>north(?:west|east)?|south(?:west|east)?|east|west|offshore)\s+of\s+(?:the\s+)?(?P<place>.+)$",
    re.I,
)
_REL = re.compile(
    r"^(?P<rel>off|near|in|at|around|by)\s+(?:the\s+)?(?P<place>.+)$",
    re.I,
)

_NEWS = re.compile(
    r"\b(warning|watch|advisory|issued|reported|kills?|killed|injure[ds]?|dead|deaths?|tsunami|felt)\b",
    re.I,
)

_KEEP_ISLAND = {
    "rhode island", "long island", "cape verde", "prince edward island",
    "vancouver island", "big island", "north island", "south island",
    "christmas island", "norfolk island", "cockburn island",
}

_THE_PLACE = re.compile(
    r"(?i)\b(islands|sea|ocean|republic|united\s+states|united\s+kingdom|"
    r"netherlands|philippines|maldives|bahamas|uae|united\s+arab\s+emirates)\b"
)

# Odd width / line-break spaces → a normal space.
_SPACEY = dict.fromkeys(map(ord, (
    "\u00a0\u202f\u2000\u2001\u2002\u2003\u2004\u2005"
    "\u2006\u2007\u2008\u2009\u200a\u3000\u205f\u1680"
)), " ")


def tidy_text(t):
    """Strip zero-width / format / control characters and normalize whitespace.

    Keeps combining marks (accents on place names). Does not strip [Sea] tags.
    """
    t = unicodedata.normalize("NFC", str(t or "")).translate(_SPACEY)
    out = []
    for ch in t:
        cat = unicodedata.category(ch)
        if cat in {"Cf", "Cc"} and ch not in "\n\t":
            continue
        if ch in {"\ufffd", "\ufffc"}:
            continue
        out.append(ch)
    return re.sub(r"\s+", " ", "".join(out)).strip()


def _trim_island(place):
    p = place.strip().rstrip(" ,;:-")
    if p.lower() not in _KEEP_ISLAND:
        p = re.sub(r"(?i)\s+Island$", "", p).strip()
    return p


def _the(place):
    p = place.strip()
    if re.match(r"(?i)^the\s+", p):
        return p
    if _THE_PLACE.search(p):
        return "the " + p
    return p


def _with_loc(place, location):
    """Append a source location (usually a country) if it is not already named."""
    loc = tidy_text(location or "")
    if not loc:
        return place
    loc = loc.split(";")[0].strip()
    if re.fullmatch(r"[A-Z]{3}(?:,\s*US[A]?)?", loc):
        return place
    if len(loc) > 60:
        return place
    parts = [p.strip() for p in loc.split(",") if p.strip()]
    pl = place.lower()
    missing = [p for p in parts if p.lower() not in pl and pl not in p.lower()]
    if not missing:
        return place
    return f"{place}, {', '.join(missing)}"


def _split_news(rest):
    """Peel a trailing news clause ('tsunami warning issued') off the place phrase."""
    rest = (rest or "").strip(" -–,;:")
    if not rest or "," not in rest:
        return rest, ""
    bits = [b.strip() for b in rest.split(",") if b.strip()]
    if len(bits) < 2:
        return rest, ""
    news_i = next((i for i, b in enumerate(bits) if _NEWS.search(b)), None)
    if news_i is None or news_i == 0:
        return rest, ""
    return ", ".join(bits[:news_i]), ", " + ", ".join(bits[news_i:])


def _place_phrase(rest, location, sea):
    """Turn a telegraphic place remainder into an English prepositional phrase."""
    rest, news = _split_news(rest)
    rest = rest.strip(" -–,;:")
    if not rest:
        loc = _with_loc("", location).lstrip(", ").strip()
        if not loc:
            return news
        rel = "off the coast of" if sea else "in"
        return f" {rel} {_the(loc)}{news}"

    m = _ADJ_SEA.match(rest)
    if m:
        place = _with_loc(_trim_island(m.group(1)), location)
        return f" near {place}{news}"

    m = _OFF_COAST.match(rest)
    if m:
        d = (m.group("dir") or "").strip().lower()
        place = _with_loc(_trim_island(m.group("place")), location)
        rel = f"off the {d} coast of" if d else "off the coast of"
        return f" {rel} {_the(place)}{news}"

    m = _OF_DIR.match(rest)
    if m:
        d = m.group("dir").lower()
        place = _with_loc(_trim_island(m.group("place")), location)
        return f" {d} of {_the(place)}{news}"

    m = _REL.match(rest)
    if m:
        rel = m.group("rel").lower()
        place = _with_loc(_trim_island(m.group("place")), location)
        return f" {rel} {_the(place)}{news}"

    place = _with_loc(_trim_island(rest), location)
    # "Central Peru" / bare country or region: "in" on land, "off the coast of" when [Sea].
    rel = "off the coast of" if sea else "in"
    # Already a preposition-led phrase we didn't match (e.g. "between X and Y"): keep it.
    if re.match(r"(?i)^(between|along|across|from)\b", place):
        return f" {place}{news}"
    return f" {rel} {_the(place)}{news}"



# Acronyms that sentence-case or str.capitalize() mangle (Us, Nato, Fda, …).
_ACRONYMS = ("US", "UK", "EU", "UN", "NATO", "FDA", "EPA", "CDC", "WHO", "FBI", "CIA", "NSA", "DHS", "FEMA", "NOAA", "NWS", "USGS", "NASA", "FAA", "DOD", "DOJ", "ICE", "ATF", "SEC", "IMF", "IAEA", "CISA", "OPEC", "UAE", "TSA", "DOE", "HHS", "NIH")
_ACRO_MAP = {a.lower(): a for a in _ACRONYMS}
_ACRO_AMBIG = {"us", "who"}  # lowercase pronouns; leave mid-sentence forms alone
_ACRO_RX = re.compile(
    r"(?<![A-Za-z])(" + "|".join(sorted(_ACRONYMS, key=len, reverse=True)) + r")(['’]s)?(?![A-Za-z])",
    re.I,
)


def keep_acronyms(text):
    """Restore usual capitals on known acronyms mangled by sentence case.

    Leaves lowercase pronouns 'us' and 'who' alone, and a sentence-initial 'Who'.
    """
    def repl(m):
        core, poss = m.group(1), m.group(2) or ""
        key = core.lower()
        if key not in _ACRO_MAP:
            return m.group(0)
        if key in _ACRO_AMBIG and core.islower():
            return m.group(0)
        if key == "who" and m.start() == 0 and core[:1].isupper() and core[1:].islower():
            return m.group(0)
        return _ACRO_MAP[key] + poss
    return _ACRO_RX.sub(repl, text or "")


def dek_duplicates_title(title, dek):
    """True when the dek restates the headline, or the headline is only a cut of the dek."""
    def norm(s):
        s = re.sub(r"[….]+$", "", s or "")
        return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
    t, d = norm(title), norm(dek)
    if not d or not t:
        return False
    if d == t or d.startswith(t) or t.startswith(d):
        return True
    tw, dw = set(t.split()), set(d.split())
    return bool(tw) and len(tw & dw) / len(tw) >= 0.8


_ELLIPSIS_TAIL = re.compile(r"(?:\u2026|\.\.\.)\s*$")


def _tokens(s):
    return re.findall(r"[a-z0-9]+", (s or "").lower())


def _titleish(s):
    """A source string that can stand in as a headline, not a paragraph."""
    s = tidy_text(s or "")
    if not s or "\n" in s:
        return ""
    s = re.sub(r"^(?:WHAT|WHERE|WHEN|CONFIDENCE|VERIFY):\s*", "", s, flags=re.I).strip()
    if _ELLIPSIS_TAIL.search(s):
        return ""
    if len(s) < 12 or len(s) > 220:
        return ""
    if s.count(".") > 2:
        return ""
    return s


def complete_title(title, sources=None):
    """If a stored title was cut or is a shortened form of a source title, prefer the fuller source.

    Never invents words. Sources may be a dek, brief lead, or original item title.
    """
    raw = tidy_text(title or "")
    if not raw:
        return raw
    cands = []
    seen = set()
    for src in sources or []:
        s = _titleish(src)
        if not s or s.lower() in seen:
            continue
        seen.add(s.lower())
        cands.append(s)

    def _best_for(core, allow_prefix):
        core = _ELLIPSIS_TAIL.sub("", core).rstrip(" ,;:-–—")
        core_toks = _tokens(core)
        best, best_score = core, -1
        cl = core.lower()
        for s in cands:
            sl = s.lower()
            if sl == cl:
                if s != core and keep_acronyms(s) == s and keep_acronyms(core) != core:
                    if 0 > best_score:
                        best, best_score = s, 0
                continue
            if allow_prefix and sl.startswith(cl) and len(s) > len(core):
                score = 1000 + len(s)
                if score > best_score:
                    best, best_score = s, score
                continue
            stoks = _tokens(s)
            if not core_toks or len(stoks) > max(len(core_toks) + 8, int(len(core_toks) * 1.6) + 3):
                continue
            i = 0
            for tok in stoks:
                if i < len(core_toks) and tok == core_toks[i]:
                    i += 1
            if i == len(core_toks) and len(s) >= len(core):
                score = 500 + len(s) - (len(stoks) - len(core_toks))
                if score > best_score:
                    best, best_score = s, score
        return best, best_score

    mid, score = _best_for(raw, allow_prefix=True)
    if score < 0:
        mid = raw
    upgraded, score2 = _best_for(mid, allow_prefix=False)
    if score2 >= 0:
        mid = upgraded
    return mid


def display_headline(title, location=None, sources=None, _gate=True):
    """Clean a story headline for the page H1, the Wire, and Share to X text.

    Idempotent. Does not invent geography: [Sea] is the only cue for
    'off the coast of', and a country is appended only when `location`
    already names it. Does not truncate. Completes a cut stored title
    from fuller source text when one is given. Restores known acronyms.
    """
    raw = str(title or "")
    sea = bool(_SEA_MARK.search(raw))
    t = tidy_text(raw)
    t = _REGION_CODE.sub("", t)
    t = _TRAIL_REGION.sub("", t)
    t = _AGENCY_PREFIX.sub("", t)
    t = _INTENSITY.sub("", t)
    t = re.sub(r"\s+", " ", t).strip(" -–,;:")
    q = _QUAKE.match(t)
    if q:
        mag = q.group("mag")
        kind = q.group("kind").lower()
        if kind.startswith("earthquake"):
            kind = "earthquake"
        elif kind.startswith("quake"):
            kind = "quake"
        phrase = _place_phrase(q.group("rest") or "", location, sea)
        t = f"M{mag} {kind}{phrase}".strip()
    t = t or tidy_text(raw)
    if sources:
        cleaned_sources = []
        for s in sources:
            if not s:
                continue
            s = tidy_text(s)
            s = _REGION_CODE.sub("", s)
            s = _TRAIL_REGION.sub("", s)
            s = _AGENCY_PREFIX.sub("", s)
            cleaned_sources.append(s)
        t = complete_title(t, cleaned_sources)
    return keep_acronyms(final_gate(t, location, sources) if _gate else t)


_SEISMIC_FEEDS = {"emsc", "usgs", "ingv", "gfz", "geofon", "geonet", "geonet nz", "jma", "csn", "neic", "seismicportal eu", "lastquake"}


def final_gate(t, location=None, sources=None):
    """Dec 5 2026 (Matt 4:19 AM ET: a quake sheet read just "EMSC"): the last publish-time guard on every title that goes through display_headline
    (story page H1 / title / og, X posts, newsletter, wire v2). A title that is only a source/feed name, a bare place, a bare alert label, or (with a
    known location) a thin fragment such as "M 4.4 - Panama" is rebuilt by the shared gate (headline_gate.full): "M4.4 earthquake near Panama".
    A good title is returned untouched. Never trims, never drops. Idempotent."""
    try:
        import headline_gate as HG
        loc = str(location or "").strip()
        if loc.lower() in ("not listed", "global", "unknown"):
            loc = ""
        t = HG.tidy(t)                       # Dec 5 2026: empty list entries ("Aruba, , Brazil"), IODA "Unknown Region in X, X"
        nq = HG.normalize_quake(t, loc, "")  # every quake source reads "M# earthquake near Place"
        if nq:
            return nq
        why = HG.why_bad(t, loc, "")
        if not why:
            return t
        if why not in ("empty", "equals-source", "equals-place", "bare-alert-label") and not (why == "thin" and loc):
            return t
        summary = ""
        for s in (sources or []):
            s = tidy_text(s or "") if s else ""
            if len(s) > 40 and _norm_src(s) != _norm_src(t):
                summary = s
                break
        kind = "quake" if (re.match(r"^\s*M\s?\d", t or "") or _norm_src(t) in _SEISMIC_FEEDS
                           or re.search(r"earthquake|quake|seismic", f"{t} {summary}", re.I)) else ""
        out = HG.full(t, kind, loc, "", summary)
        return out or t
    except Exception:
        return t


# ---- source-name guard (Dec 4 2026, Matt t576u: the map sheet headline read just "EMSC" for a Mindanao quake) ----
# A headline is never a bare source or feed name. Quakes and volcanoes always say what happened.
SOURCE_NAMES = {s.lower() for s in _SOURCE_FEEDS} | {
    "emsc", "usgs", "seismicportal.eu", "earthquake.usgs.gov", "geonet nz", "geonet", "gdacs", "noaa", "nws", "weather.gov",
    "smithsonian", "gvp", "volcano discovery", "volcanodiscovery", "european-mediterranean seismological centre",
}
_MAG = re.compile(r"(?:\bM\s?|magnitude\s+)(\d+(?:\.\d+)?)", re.I)


def _norm_src(s):
    return re.sub(r"[\s:;,.\-–]+", " ", str(s or "").lower()).strip()


def is_source_name(text, src=""):
    """True when the headline is empty or only a feed / outlet name (EMSC, USGS:, the row's own source)."""
    n = _norm_src(text)
    if not n:
        return True
    if n in SOURCE_NAMES:
        return True
    return bool(src and n == _norm_src(src))


def descriptive_headline(title, kind="", loc="", src="", summary=""):
    """display_headline(), but never a bare source name: a quake or volcano with a name-only title becomes
    "M4.5 earthquake near Davao, Mindanao" / "Volcanic activity near X". Any other kind with a name-only title returns ''
    so the caller can hide the row. Idempotent."""
    h = display_headline(title, location=loc or None, _gate=False)
    if not is_source_name(h, src):
        return h
    place = tidy_text(loc or "").split(";")[0].strip(" ,")
    k = str(kind or "").lower()
    blob = f"{title} {summary}"
    if k in ("quake", "earthquake") or re.search(r"earthquake|quake|seismic", blob, re.I):
        m = _MAG.search(blob)
        lead = f"M{m.group(1)} earthquake" if m else "Earthquake"
        return f"{lead} near {place}" if place else lead
    if k in ("volcano", "volcanic") or re.search(r"volcan|eruption", blob, re.I):
        return f"Volcanic activity near {place}" if place else "Volcanic activity"
    return ""
