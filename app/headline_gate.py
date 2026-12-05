"""One shared headline gate (Dec 4 2026, Matt: "titles on the map are very very short").

Every story headline that reaches the map, /wire, the live feed or X must say what happened and where.
Nothing is trimmed, held or dropped here. A headline that is only a place, a country, a source, a bare alert
label ("Yellow Advisory", "Alert white"), a digest title or a thin fragment is REBUILT into a full headline from the
story's own facts (kind + summary + location + source). The rebuild is deterministic and always passes the gate.

    ok(title, loc, src)                          -> bool (the gate)
    full(title, kind, loc, src, summary)         -> a headline that passes the gate (the original when it already does)
"""
import re

MIN_WORDS = 5

_AGENCY = re.compile(r"^(?:INGV|JMA|EMSC|USGS|GFZ|GDACS|GEOFON|HANS|IODA|PTWC|NEIC|IMO|BMKG|PHIVOLCS|PAGASA|SWPC|EONET|GeoNet|MeteoAlarm|LastQuake|AFAD|CSN|CWA|GNS|BMKG)\s*:\s*", re.I)
_WORD = re.compile(r"[A-Za-z0-9\u00C0-\u024F][A-Za-z0-9\u00C0-\u024F'’./-]*")
_QUAKE = re.compile(r"^\s*M\s*(\d+(?:\.\d+)?)\s*(?:[-–—]\s*|\s+)?(earthquakes?|quakes?)?\b\s*(.*)$", re.I)
_QUAKE_OK = re.compile(r"\bM\s?\d+(?:\.\d+)?\s+(?:earthquake|quake)\s+(?:near|in|off|of|offshore|\d+\s*km|south|north|east|west|southeast|southwest|northeast|northwest)\b.{3,}", re.I)
_COLOR = r"(?:white|yellow|orange|red|green|blue|amber|grey|gray|purple)"
_BARE_CAP = re.compile(
    r"^\s*(?:alert\s+" + _COLOR + r"|" + _COLOR + r"\s+(?:alert|advisory|warning|watch|level|notification)|"
    r"(?:other|no|minor|moderate|severe|extreme)\s+(?:dangers?|hazards?|risk|warnings?|alerts?|advisor(?:y|ies))|"
    r"(?:severe\s+)?(?:thunderstorms?|rain|snow|wind|heat|cold|fog|ice|frost|flood(?:s|ing)?|storms?|gales?|lightning|hail)"
    r"(?:\s+(?:warning|watch|advisory|alert))?|"
    r"(?:warning|watch|advisory|alert|notification|bulletin|update|statement|message|notice)s?)\s*[.!:]*\s*$", re.I)
_DIGEST = re.compile(r"\b(?:news\s+highlights?|daily\s+(?:digest|brief|summary|roundup)|weekly\s+(?:digest|roundup|summary)|"
                     r"roundup|round-up|top\s+stories|headlines\s+(?:for|of)|newsletter|travel\s+advice|press\s+briefing|"
                     r"in\s+brief|morning\s+brief|evening\s+brief)\b", re.I)
_TRAIL = re.compile(r"\b(?:the|a|an|of|and|or|in|on|for|to|at|by|with|from|as)\s*$", re.I)


def _norm(s):
    return re.sub(r"[\s:;,.\-–—'’\"]+", " ", str(s or "").lower()).strip()


def words(t):
    return _WORD.findall(str(t or ""))


def _loc_parts(loc):
    parts = [p.strip() for p in str(loc or "").split(",") if p.strip()]
    return parts


def equals_place(title, loc):
    """The headline is only the place (or one piece of it): 'Ukraine', 'Kyiv, Ukraine', 'Fleet, England'."""
    n = _norm(title)
    if not n or len(n.split()) > 4:       # a longer label is a descriptive name ("Prescribed Fire Ruby Springs RX, Harney, Oregon")
        return False
    l = _norm(loc)
    if n == l:
        return True
    parts = {_norm(p) for p in _loc_parts(loc)}
    if n in parts:
        return True
    # every word of the title is a word of the location ("Kyiv Ukraine" vs "Kyiv, Kyiv City, Ukraine")
    tw, lw = set(n.split()), set(l.split())
    return bool(tw) and len(tw) <= 4 and tw <= lw


def equals_source(title, src):
    n = _norm(title)
    if not n:
        return True
    try:
        import headline_clean as HC
        if HC.is_source_name(title, src):
            return True
    except Exception:
        pass
    return bool(src and n == _norm(src))


def is_quake_pattern(title):
    """'M4.6 earthquake near Buala, Solomon Islands' / 'M4.6 earthquake Vanuatu'-style (a magnitude, the word, and a place)."""
    return bool(_QUAKE_OK.search(_AGENCY.sub("", str(title or "").strip())))


def why_bad(title, loc="", src=""):
    """'' when the headline is fine, else the reason it fails the gate."""
    t = _AGENCY.sub("", str(title or "").strip()).strip()
    if not t:
        return "empty"
    if equals_source(t, src):
        return "equals-source"
    if equals_place(t, loc):
        return "equals-place"
    if _BARE_CAP.match(t):
        return "bare-alert-label"
    if is_quake_pattern(t):
        return ""
    if _DIGEST.search(t) and len(words(t)) < 8 and not re.search(r"\b(?:publishes|issues|releases)\b", t):
        return "digest"
    if len(words(t)) < MIN_WORDS:
        return "thin"
    if _TRAIL.search(t):
        return "dangling"
    return ""


def ok(title, loc="", src=""):
    return not why_bad(title, loc, src)


# ---------------------------------------------------------------------------------------------- tidy + quake format (Dec 5 2026, Matt t602u)
_DIRW = (r"(?:north|south|east|west|northeast|northwest|southeast|southwest|north-east|north-west|south-east|south-west|"
         r"northern|southern|eastern|western|central)")
_LOWER_WORDS = {"of", "the", "and", "off", "in", "on", "to", "de", "del", "la", "le"}


def tidy(t):
    """Defects a feed leaves inside a title: an empty list entry ("Aruba, , Brazil"), a stray comma before ':' or ')', and an IODA
    "Unknown Region in X, X" label. Never trims or shortens a real headline."""
    s = str(t or "")
    if not s:
        return s
    s = re.sub(r"\bUnknown Region in ([^,:]+?),\s*\1(?=\s*[:,]|\s|$)", r"\1", s, flags=re.I)
    s = re.sub(r"\bUnknown Region in\s+", "", s, flags=re.I)
    s = re.sub(r",(?:\s*,)+", ",", s)
    s = re.sub(r"\s+,", ",", s)
    s = re.sub(r",\s*(?=[:)\]])", "", s)
    s = re.sub(r"^[,\s]+", "", s)
    s = re.sub(r"\s{2,}", " ", s)
    return s.strip() if s != str(t) else s


def clean_region(reg):
    """EMSC/GEOFON region names carry a direction or "Near" prefix: "Near East Coast Of Kamchatka" -> "East Coast of Kamchatka",
    "South Of Kermadec Islands" -> "Kermadec Islands", "Southeast Of Easter Island" -> "Easter Island". "Near Islands" (Aleutians) stays."""
    r = re.sub(r"\s+", " ", str(reg or "")).strip(" ,-")
    r = re.sub(r"^near\s+(?!islands\b)(?:the\s+)?", "", r, flags=re.I)
    r = re.sub(r"^" + _DIRW + r"(?:\s+part)?\s+of\s+(?:the\s+)?", "", r, flags=re.I)
    r = re.sub(r"^\d+(?:\.\d+)?\s*km(?:\s+" + _DIRW + r"(?:-" + _DIRW + r")?|\s+[NESW]{1,3})?\s+of\s+", "", r, flags=re.I)
    r = re.sub(r"^within\s+\d+(?:\.\d+)?\s*km\s+of\s+", "", r, flags=re.I)
    r = re.sub(r"^adjacent sea of\s+", "", r, flags=re.I)
    r = re.sub(r"(?<=\s)(Of|The|And|In|On|To)(?=\s)", lambda m: m.group(1).lower(), r)
    return r[:1].upper() + r[1:] if r else r


_QK_A = re.compile(r"^M\s?(\d+(?:\.\d+)?)\s*[-\u2013\u2014]\s*(.+)$")                                   # USGS "M 5.0 - 7 km WNW of Tonosi, Panama"
_QK_B = re.compile(r"^M\s?(\d+(?:\.\d+)?)\s+(?:earthquake|quake)\b\s*[-\u2013\u2014:,]?\s*(.*)$", re.I)     # EMSC/AFAD/GeoNet/JMA "M4.0 quake 35 km ... (MMI 3)"
_QK_TAIL = re.compile(r"\s*(?:\((?:MMI|depth|max)[^)]*\)|,\s*max seismic intensity\s*\S+|\(depth[^)]*\))\s*$", re.I)


def quake_where(rest):
    """The place phrase after "M# earthquake ": "near Tonosi, Panama", "northwest of the Kuril Islands", "in Mexico", "off the coast of Oregon".
    A direction prefix ("South Of X", "Southeast of X") keeps its direction in lower case; "Near", a distance ("35 km north-east of X"), "Adjacent Sea of" and
    a doubled "near Near" are stripped; anything else gets "near". Returns '' when there is no place."""
    r = re.sub(r"\s+", " ", str(rest or "")).strip(" ,-")
    r = re.sub(r"^(?:near|in)\s+(?=near\s+(?!islands\b))", "", r, flags=re.I)        # "near Near East Coast ..." -> "Near East Coast ..."
    r = re.sub(r"^(?:in\s+)(?=" + _DIRW + r"\s+of\s)", "", r, flags=re.I)
    if re.match(r"^(?:off|offshore)\b", r, re.I):
        return r
    m = re.match(r"^(?:near\s+)?(" + _DIRW + r"(?:-" + _DIRW + r")?)\s+of\s+(the\s+)?(.+)$", r, re.I)
    if m and not re.match(r"^(?:coast|part|side|shore)\b", m.group(3), re.I):
        return "%s of %s%s" % (m.group(1).lower(), (m.group(2) or "").lower(), clean_region(m.group(3)))
    if re.match(r"^in\s+\S", r, re.I):
        return "in " + clean_region(r[3:])
    r = re.sub(r"^near\s+(?!islands\b)", "", r, flags=re.I)
    place = clean_region(r)
    return ("near " + place) if place else ""


def normalize_quake(title, loc="", src="", force=False):
    """'M# earthquake near Place' for every quake source (USGS, GeoNet, JMA, AFAD, EMSC, GEOFON, INGV ...). Returns the rewritten title, or '' when the
    title is not a magnitude-led quake headline, is already in a good form ("near X", "in X", "off X", "northwest of X"), or no place can be read.
    Idempotent. The place keeps its country when the row's location has one. Never trims a real place."""
    t = _AGENCY.sub("", str(title or "").strip()).strip()
    m = _QK_B.match(t) or _QK_A.match(t)
    if not m:
        return ""
    mag, rest = m.group(1), (m.group(2) or "").strip()
    for _ in range(2):
        rest = _QK_TAIL.sub("", rest).strip(" ,-")
    lp = _loc_parts(loc)
    where = quake_where(rest)
    if (not where or re.search(r"location pending|unknown", where, re.I)) and lp:
        where = "near " + (clean_region(lp[0]) if len(lp) == 1 else ", ".join([clean_region(lp[0])] + lp[1:]))
    if not where:
        return ""
    if "," not in where and len(lp) >= 2 and _norm(lp[-1]) and _norm(lp[-1]) not in _norm(where) and not re.match(r"^(?:off|offshore)\b", where):
        where = f"{where}, {lp[-1]}"
    return f"M{mag} earthquake {where}"


# ---------------------------------------------------------------------------------------------- the rebuild
_OUTLET_TAIL = re.compile(r"\s+(?:briefings?(?: and statements?)?|press releases?|press|news(?: releases?)?|statements?|newsroom|media centre|media center)\s*$", re.I)
_KIND_LEAD = {   # kind -> what happened, when all we know is that something did, and where
    "conflict": "Fighting reported", "terror": "Attack reported", "unrest": "Unrest reported", "hurricane": "Tropical cyclone activity reported",
    "crash": "Crash reported", "wreck": "Crash reported", "hazard": "Hazard reported", "infra": "Infrastructure disruption reported",
    "outage": "Outage reported", "tornado": "Tornado activity reported", "flood": "Flooding reported", "winter": "Winter weather reported",
    "weather": "Severe weather reported", "quake": "Earthquake reported", "volcano": "Volcanic activity reported", "wildfire": "Wildfire reported",
    "crime": "Crime incident reported", "politics": "Political development reported", "outbreak": "Disease outbreak reported",
    "cyber": "Cyber incident reported", "uap": "UAP report", "markets": "Market move reported", "crypto": "Crypto market move reported",
    "space": "Space event reported", "other": "Incident reported",
}


def _outlet(src):
    s = re.sub(r"\s*\([^)]*\)\s*$", "", str(src or "")).strip()
    s = s.split(":")[-1].strip() if re.match(r"^[A-Z][A-Za-z .]+:\s", s) else s
    s = _OUTLET_TAIL.sub("", s).strip(" -–,")
    return s


def _cap(s):
    s = str(s or "").strip()
    return s[:1].upper() + s[1:]


def _lead_sentence(summary):
    """The story's own first sentence, only when it is a clean, complete headline-sized line."""
    s = re.sub(r"^\s*WHAT:\s*", "", str(summary or ""), flags=re.I).strip()
    if not s:
        return ""
    m = re.match(r"(.+?[.!?])(?:\s|$)", s)
    cand = (m.group(1) if m else s).strip().rstrip(".")
    if "\u00b7" in cand or re.match(r"^via\b", cand, re.I) or re.search(r"(?:\u2026|\.\.\.)\s*$", cand) or len(cand) > 190 or len(words(cand)) < 6:
        return ""
    return cand


def _mentions(text, loc):
    tl = _norm(text)
    return any(_norm(p) and _norm(p) in tl for p in _loc_parts(loc))


def _alert_phrase(t):
    """'Yellow Advisory' / 'Alert white' / 'Other dangers' / 'Severe Thunderstorms' -> 'yellow advisory' style noun phrase."""
    t = _norm(t)
    m = re.match(r"^alert (" + _COLOR + r")$", t)
    if m:
        return m.group(1) + " weather alert"
    m = re.match(r"^(" + _COLOR + r") (alert|advisory|warning|watch|level|notification)$", t)
    if m:
        return m.group(1) + " weather " + m.group(2)
    if re.search(r"\b(warning|watch|advisory|alert)$", t):
        return t
    return t + " warning"


def _volcano(t):
    m = re.match(r"^(.*?\bvolcano)\s+([A-Z/]{3,})(?:\s*[/-]\s*([A-Z]+))?\s*$", t)
    return m


def full(title, kind="", loc="", src="", summary=""):
    """The headline to show. A good one comes back untouched; a bare/thin one is rebuilt into a full headline."""
    raw = tidy(str(title or "").strip())
    nq = normalize_quake(raw, loc, src)
    if nq:
        return nq
    if not why_bad(raw, loc, src):
        return _AGENCY.sub("", raw).strip() or raw       # a feed prefix ("EMSC: ...") is not part of the headline
    t = _AGENCY.sub("", raw).strip()
    k = str(kind or "").lower()
    place = ", ".join(_loc_parts(loc)) or ""
    out = ""
    qm = _QUAKE.match(t)
    blob = f"{raw} {summary}"
    if qm and (qm.group(2) or k in ("quake", "earthquake")):       # 'M 3.9 - Myanmar', 'M4.6 earthquake Vanuatu'
        mag, tail = qm.group(1), (qm.group(3) or "").strip(" -–,")
        where = place if (place and (not tail or _norm(tail) in _norm(place) or _norm(place) in _norm(tail) or len(_norm(place)) >= len(_norm(tail)))) else tail
        if tail and where and _norm(tail) not in _norm(where):
            where = f"{tail}, {where}"
        out = (f"M{mag} earthquake {where}" if re.match(r"^\d+\s*km\b", where or "") else f"M{mag} earthquake near {where}") if where else f"M{mag} earthquake"
        if "," not in out and place and _norm(place) not in _norm(out):
            out += f", {place}"
    if not out and (k in ("quake", "earthquake") or re.search(r"earthquake|quake|seismic", blob, re.I)):   # a bare "EMSC" / "USGS" on a quake row
        mm = re.search(r"(?:\bM\s?|magnitude\s+)(\d+(?:\.\d+)?)", blob, re.I)
        if mm and place:
            out = f"M{mm.group(1)} earthquake near {place}"
    if not out and re.search(r"volcano", t, re.I):
        vm = _volcano(t)
        if vm:
            lvl = vm.group(2) + (("/" + vm.group(3)) if vm.group(3) else "")
            out = f"{vm.group(1)} under {lvl} alert" + (f" in {place}" if place else "")
        else:
            out = f"{_cap(t)} volcanic activity reported" + (f" in {place}" if place else "")
    if not out and _BARE_CAP.match(t):
        who = _outlet(src)
        out = f"{_cap(_alert_phrase(t))} issued" + (f" for {place}" if place else "") + (f" by {who}" if who and _norm(who) not in _norm(place) else "")
    if not out:
        m = re.match(r"^([A-Za-z][A-Za-z ]{2,28}?):\s*([^:]{2,40})$", t)           # 'Fatal crash: Pollock'
        if m and len(words(m.group(1))) <= 3:
            lab, tail = m.group(1).strip(), m.group(2).strip()
            out = f"{lab} reported in {place}" if (not tail or _norm(tail) in _norm(place)) else f"{lab} reported near {tail}" + (f" in {place}" if place else "")
        elif _norm(t) and not equals_place(t, loc) and not equals_source(t, src) and len(words(t)) >= 2:
            who = _outlet(src)
            if _DIGEST.search(t) or _BARE_CAP.match(t):
                out = f"{who or 'Officials'} publishes {t}"
            else:
                out = f"{who} publishes {t}" if who and _norm(who) not in _norm(t) else t
            if place and not _mentions(out, loc):
                out += f" for {place}" if (_DIGEST.search(t) or "advice" in t.lower()) else f", {place}"
    if not out:    # a bare place or source name: the story's own first sentence, else say what kind of thing happened there
        sent = _lead_sentence(summary)
        if sent and not re.search(r"\bLocation:|\b(?:I|we|our)\b", sent) and not equals_source(sent, src) and not equals_place(sent, loc):
            out = sent
    if not out:
        lead = _KIND_LEAD.get(k) or _KIND_LEAD["other"]
        who = _outlet(src)
        out = f"{lead} in {place}" if place else lead
        if who and place and len(words(out)) < MIN_WORDS + 1 and not equals_place(who, loc):
            out += f", per {who}"
    out = re.sub(r"\s+", " ", out).strip()
    guard = 0
    while why_bad(out, loc, src) and guard < 3:     # guarantee: pad with the facts we know, never with invention
        guard += 1
        lead = _KIND_LEAD.get(k) or _KIND_LEAD["other"]
        if not _mentions(out, loc) and place:
            out = f"{out}, {place}"
        elif len(words(out)) < MIN_WORDS:
            out = f"{lead}: {out}" if _norm(lead) not in _norm(out) else f"{out} (details developing)"
        elif _TRAIL.search(out):
            out = _TRAIL.sub("", out).strip(" ,;:-") + f" ({lead.lower()})"
        else:
            out = f"{lead}: {out}"
    return out


_MEMO = {}


def full_memo(title, kind="", loc="", src="", summary=""):
    key = (title, kind, loc, src, (summary or "")[:160])
    r = _MEMO.get(key)
    if r is None:
        if len(_MEMO) > 20000:
            _MEMO.clear()
        r = _MEMO[key] = full(title, kind, loc, src, summary)
    return r
