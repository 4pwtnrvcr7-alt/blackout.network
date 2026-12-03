"""Newsletter place-label sanitizer (Dec 2 2026, Matt: an Alaska quake was labelled "ALEUTIAN ISLANDS, JAPAN").

Some upstream feeds (JMA/EMSC) name a place and tack on their own country ("Aleutian Islands, Japan"). The western
Aleutians (Rat, Near, Andreanof, Delarof Islands, Attu, Adak, Kiska) sit on the antimeridian, roughly 170E-180E and
50N-55N, and the Aleutian chain at any longitude is Alaska. Pure functions; no network, no database.
"""
import re

_ALEUT_TXT = re.compile(r"\b(aleutians?|rat islands?|near islands?|andreanof|delarof|fox islands?|islands? of four mountains|"
                        r"attu|kiska|adak|amchitka|shemya|unalaska|dutch harbor|semisopochnoi)\b", re.I)
_BAD_COUNTRY = re.compile(r",?\s*\b(japan|russia|russian federation|kamchatka|kuril\w*|none|unknown)\b\s*$", re.I)
ALASKA_LABEL = "Aleutian Islands, Alaska"

def in_aleutian_box(lat, lon):
    """Aleutian arc: 50-56N, from 170E eastward across the antimeridian to 155W (west of the Alaska Peninsula tip)."""
    try: lat = float(lat); lon = float(lon)
    except (TypeError, ValueError): return False
    return 50.0 <= lat <= 56.5 and (lon >= 170.0 or -180.0 <= lon <= -155.0)

def is_alaska_aleutian(place=None, lat=None, lon=None, text=None):
    """True when the text names an Aleutian place, or the point is on the Aleutian arc and the text does not name another country's place."""
    blob = " ".join(str(x or "") for x in (place, text))
    if _ALEUT_TXT.search(blob): return True
    return False

def fix_place(place, lat=None, lon=None, text=None):
    """-> corrected place label. Anything that is not an Aleutian/Rat Islands place is returned unchanged."""
    p = (place or "").strip()
    if not is_alaska_aleutian(p, lat, lon, text):
        # coordinates alone: only when the label is empty or claims Japan/Russia for a point on the Aleutian arc
        if in_aleutian_box(lat, lon) and (not p or _BAD_COUNTRY.search(p)) and not re.search(r"kamchatka|kuril|komandor", f"{p} {text or ''}", re.I):
            return ALASKA_LABEL
        return p
    if re.search(r"alaska", p, re.I) and not _BAD_COUNTRY.search(p): return p
    m = re.search(r"\b(rat islands?|near islands?|andreanof islands?|fox islands?|delarof islands?)\b", f"{p} {text or ''}", re.I)
    if m:
        name = m.group(1).title().replace("Island ", "Islands ")
        if not name.lower().endswith("s"): name += "s"
        return f"{name}, Alaska"
    return ALASKA_LABEL
