"""Deterministic city + full state/province + country + all discussed-location hashtags.

Matt (t340u-t342u, Dec 2 2026): "State tags man. SMH. City state country. All stories is
location data exists. Always. All locations discussed. In each story."

A 2-letter admin abbreviation like CO in "Pueblo, CO" or "Fairbanks AK" always expands to
the full CamelCase tag (#Colorado, #Alaska). Tags are ordered City → State/Province →
Country, then any additional places the story names. Generic fillers (#News, #Global,
#Alert) never crowd out a real city, state, or country. #Latest and #Listed are never emitted.
"""
from __future__ import annotations
import json, os, re, unicodedata

MAX_LEN = 18
MAX_HASHTAGS = 7

# ------------------------------------------------------------------------------------------------- admin tables
# 50 US states + DC + territories: abbreviation -> CamelCase tag (full name, never the 2-letter code)
US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa",
    "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri",
    "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "NewHampshire", "NJ": "NewJersey",
    "NM": "NewMexico", "NY": "NewYork", "NC": "NorthCarolina", "ND": "NorthDakota", "OH": "Ohio",
    "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "RhodeIsland", "SC": "SouthCarolina",
    "SD": "SouthDakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "WestVirginia", "WI": "Wisconsin", "WY": "Wyoming",
    "DC": "DC",
    "PR": "PuertoRico", "GU": "Guam", "VI": "USVirginIslands", "AS": "AmericanSamoa", "MP": "Marianas",
}
# 2-letter codes that are also common English words: only accept in comma / "in City, XX" context, never bare.
AMBIGUOUS_ABBR = {"IN", "OR", "ME", "HI", "OK", "OH", "LA", "DE", "PA", "MA", "MO", "ID", "AL", "AR", "MD", "WA", "CO", "VA", "MT", "NC", "RI", "CT"}

CA_PROVINCES = {
    "AB": "Alberta", "BC": "BritishColumbia", "MB": "Manitoba", "NB": "NewBrunswick",
    "NL": "Newfoundland", "NS": "NovaScotia", "NT": "NWT", "NU": "Nunavut", "ON": "Ontario",
    "PE": "PrinceEdwardIsland", "QC": "Quebec", "SK": "Saskatchewan", "YT": "Yukon",
}
# Full names / aliases (lowercase, punctuation stripped) -> tag
_ADMIN_NAME = {}
for _code, _tag in {**US_STATES, **CA_PROVINCES}.items():
    _ADMIN_NAME[_tag.lower()] = _tag
    _ADMIN_NAME[_code.lower()] = _tag
_ADMIN_NAME.update({
    "districtofcolumbia": "DC", "washington dc": "DC", "washington d c": "DC", "washington d.c.": "DC",
    "washington state": "Washington", "state of washington": "Washington",
    "puerto rico": "PuertoRico", "american samoa": "AmericanSamoa",
    "us virgin islands": "USVirginIslands", "virgin islands": "USVirginIslands", "u.s. virgin islands": "USVirginIslands",
    "northern mariana islands": "Marianas", "mariana islands": "Marianas", "cnmi": "Marianas",
    "northwest territories": "NWT", "newfoundland and labrador": "Newfoundland", "labrador": "Labrador",
    "prince edward island": "PrinceEdwardIsland", "british columbia": "BritishColumbia",
    "new brunswick": "NewBrunswick", "nova scotia": "NovaScotia",
    "new hampshire": "NewHampshire", "new jersey": "NewJersey", "new mexico": "NewMexico",
    "new york": "NewYork", "north carolina": "NorthCarolina", "north dakota": "NorthDakota",
    "south carolina": "SouthCarolina", "south dakota": "SouthDakota", "rhode island": "RhodeIsland",
    "west virginia": "WestVirginia",
})
US_STATE_TAGS = {v.lower() for k, v in US_STATES.items() if k not in ("PR", "GU", "VI", "AS", "MP")}
CA_PROVINCE_TAGS = {v.lower() for v in CA_PROVINCES.values()} | {"labrador"}

# Multi-word / non-obvious place compounds that must pass the X tag guard (<= 18 chars, never a 2-letter code)
PLACE_COMPOUNDS = {
    "NewYork", "NewJersey", "NewMexico", "NewHampshire", "NewOrleans", "NewDelhi", "NewZealand",
    "NorthCarolina", "NorthDakota", "SouthCarolina", "SouthDakota", "RhodeIsland", "WestVirginia",
    "PuertoRico", "AmericanSamoa", "USVirginIslands", "VirginIslands",
    "BritishColumbia", "NewBrunswick", "NovaScotia", "PrinceEdwardIsland",
    "WashingtonDC", "LosAngeles", "SanFrancisco", "SanDiego", "SanAntonio", "SanJose", "LasVegas",
    "SaltLakeCity", "KansasCity", "MexicoCity", "HongKong", "TelAviv", "CapeTown", "BuenosAires",
    "ElSalvador", "CostaRica", "SriLanka", "SierraLeone", "SouthAfrica", "SaudiArabia",
    "UnitedKingdom", "NorthKorea", "SouthKorea", "PapuaNewGuinea", "SolomonIslands",
    "BajaCalifornia", "NuevoLeon", "QuintanaRoo", "SaoPaulo", "RioDeJaneiro",
    "NorthernIreland", "NewSouthWales", "WesternAustralia", "SouthAustralia", "WesternSahara",
    "DominicanRepublic", "BurkinaFaso", "IvoryCoast", "SouthSudan", "NorthMacedonia",
    "MiddleEast", "WestBank", "EastJerusalem", "GazaStrip",
}
PLACE_COMPOUNDS_L = {t.lower(): t for t in PLACE_COMPOUNDS}
_PLACE_SUFFIX = {"county", "parish", "borough"}
_LANDMARK_SUFFIX = {"ridge", "range", "valley", "peak", "mountain", "island", "basin", "plateau", "hills", "desert"}

# Country aliases (lowercase). Bare "us" / "america" / short ambiguous names are only accepted as a whole label part.
_COUNTRY_FALLBACK = """
USA: united states of america|united states|u.s.a.|u.s.|usa
UK: united kingdom|great britain|britain|u.k.|uk
Canada: canada
Mexico: mexico
Japan: japan
Indonesia: indonesia
Philippines: philippines|the philippines
Albania: albania
France: france
Germany: germany
Ukraine: ukraine
China: china
India: india
Australia: australia
NewZealand: new zealand
Brazil: brazil
Colombia: colombia
Italy: italy
Spain: spain
Russia: russia|russian federation
SouthKorea: south korea
NorthKorea: north korea
Israel: israel
Palestine: palestine|gaza strip|gaza|west bank
Iran: iran
Iraq: iraq
Turkey: turkey|turkiye|türkiye
Egypt: egypt
Nigeria: nigeria
SouthAfrica: south africa
Thailand: thailand
Vietnam: vietnam
Taiwan: taiwan
HongKong: hong kong
UAE: united arab emirates|uae
SaudiArabia: saudi arabia
Pakistan: afghanistan|wait
""".replace("Pakistan: afghanistan|wait", "Pakistan: pakistan\nAfghanistan: afghanistan")

COUNTRY = {}
for _ln in _COUNTRY_FALLBACK.strip().splitlines():
    if ":" not in _ln: continue
    _tag, _al = _ln.split(":", 1)
    for _a in _al.strip().split("|"):
        if _a.strip(): COUNTRY[_a.strip()] = _tag.strip()

# Ambiguous country aliases: only as a whole comma-delimited part, never inside running text
_TEXT_SKIP = {"us", "america", "georgia", "jordan", "chad", "niger", "guinea", "congo", "wales",
              "turkey", "mali", "oman", "samoa", "tonga", "fiji"}

_UK_NATIONS = {"england": "England", "scotland": "Scotland", "wales": "Wales", "northern ireland": "NorthernIreland"}
_REGIONS = {"arctic": "Arctic", "antarctic": "Antarctic", "antarctica": "Antarctic", "caribbean": "Caribbean",
            "mediterranean": "Mediterranean", "balkans": "Balkans", "caucasus": "Caucasus", "sahel": "Sahel",
            "sahara": "Sahara", "siberia": "Siberia", "patagonia": "Patagonia", "himalaya": "Himalaya",
            "himalayas": "Himalaya", "scandinavia": "Scandinavia", "polynesia": "Polynesia", "melanesia": "Melanesia",
            "micronesia": "Micronesia", "middle east": "MiddleEast", "west bank": "WestBank"}

_NOLOC = {"", "not listed", "global", "worldwide", "unknown", "n/a", "none", "multiple", "various", "unknown location"}
_GENERIC_WORDS = {
    "the", "a", "an", "and", "or", "of", "in", "on", "at", "to", "for", "from", "with", "near", "off", "offshore",
    "north", "south", "east", "west", "northern", "southern", "eastern", "western", "central", "mid", "upper", "lower",
    "service", "national", "weather", "warning", "watch", "advisory", "alert", "issued", "county", "parish", "borough",
    "region", "area", "zone", "coast", "coastal", "island", "islands", "sea", "ocean", "ridge", "range", "below",
    "above", "under", "over", "ft", "feet", "km", "mi", "miles", "heavy", "freezing", "spray", "storm", "winter",
    "state", "province", "prefecture", "district", "territory", "republic", "autonomous", "muslim", "united",
    "until", "after", "before", "during", "about", "office", "department", "agency", "bureau", "center", "centre",
    "station", "airport", "harbor", "harbour", "port", "city", "town", "village", "part", "parts", "place",
}
_PLACE_PREFIX = re.compile(
    r"^(?:\d+(?:\.\d+)?\s*(?:km|mi)\s+[NSEW]{1,3}\s+of|offshore|near|off the coast of|off|north of|south of|"
    r"east of|west of|coastal)\s+",
    re.I,
)
_ELEVATION = re.compile(r"\b(?:below|above|under|over)\s+\d[\d,]*(?:\s*(?:ft|feet|m|meters?|km))?\b", re.I)

# "Pueblo, CO" / "Pueblo, Colorado" / "Toronto, ON" / "St. Louis, MO" / "Washington, D.C."
_CITY_ADMIN = re.compile(
    r"\b([A-Z][a-z]{2,}(?:[ .\-][A-Z][a-z]{2,}){0,2}),\s+"
    r"(D\.?C\.?|[A-Z]{2}|[A-Z][a-z]+(?:[ -][A-Z][a-z]+){0,2})\b"
)
# "in Fairbanks AK" / "in Portland, OR" / "near Pueblo, CO" (abbrev may omit the comma)
_IN_CITY_ADMIN = re.compile(
    r"\b(?:in|near|at|outside|around|over|across|from)\s+"
    r"([A-Z][a-z]{2,}(?:[ .\-][A-Z][a-z]{2,}){0,2}),?\s+"
    r"(D\.?C\.?|[A-Z]{2})\b"
)
_NAME = r"(?:[A-Z][a-z]{1,}|[A-Z]{2})"   # El, La, St, Mc, plus longer words
_COUNTY_RX = re.compile(
    r"\b(?:(?:North|South|East|West|Northern|Southern|Eastern|Western|Central)\s+)?"
    r"(" + _NAME + r"(?:[ -]" + _NAME + r")?)\s+County\b"
)
_LANDMARK_RX = re.compile(
    r"\b(" + _NAME + r"(?:[ -]" + _NAME + r")?)\s+"
    r"(Ridge|Range|Valley|Peak|Mountain|Mountains|Basin|Plateau|Hills|Desert)\b"
)
_CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z]|[0-9]|$)|[A-Z][a-z]+|[a-z]+|[0-9]+")
_US_ALIAS_RX = re.compile(r"(?<![A-Za-z])(?:the\s+)?(U\.S\.A\.|U\.S\.|USA|United States(?:\s+of\s+America)?)(?![A-Za-z])", re.I)
_SAID_RX = re.compile(r"\s+(?:said|told|says|tells|say|telling)\b", re.I)

# ------------------------------------------------------------------------------------------------- formatting
def pascal(s):
    """'El Paso County' -> 'ElPasoCounty', 'Côte d'Ivoire' -> 'CoteDIvoire'. '' when nothing usable remains."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    words = re.findall(r"[A-Za-z0-9]+", s)
    out = "".join(w if (w.isupper() and 1 < len(w) <= 4) or any(c.isupper() for c in w[1:]) else w[:1].upper() + w[1:]
                  for w in words)
    return out if re.match(r"^[A-Z]", out or "") else ""


def camel_words(tag):
    s = (tag or "").lstrip("#")
    if not s:
        return []
    if s.isupper() and s.isalnum() and 2 <= len(s) <= 6:
        return [s]
    return _CAMEL.findall(s) or [s]


def _norm_key(s):
    return re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()).strip()


# 2-letter admin codes must never be emitted as tags (CO -> Colorado). Acronyms we do emit:
_ACR_OK = {"DC", "UK", "US", "EU", "UN", "UAE", "USA", "NWT", "DRC", "NMI"}

def _legal(tag):
    """A location hashtag body we are willing to emit (looser than x_tag_guard.ok_tag for 2-word cities)."""
    s = (tag or "").lstrip("#")
    if not s or not s.isalnum() or s.isdigit() or not s[0].isupper():
        return False
    if len(s) < 2 or len(s) > MAX_LEN:
        return False
    if s.lower() in {"latest", "listed", "notlisted"}:
        return False
    # never emit a raw 2-letter state/province abbreviation
    if re.fullmatch(r"[A-Z]{2}", s) and s not in _ACR_OK:
        return False
    if s.lower() in PLACE_COMPOUNDS_L:
        return True
    words = camel_words(s)
    if len(words) >= 4:
        return False
    if len(words) == 3:
        return words[-1].lower() in _PLACE_SUFFIX
    if len(words) == 2:
        if words[-1].lower() in (_PLACE_SUFFIX | _LANDMARK_SUFFIX) or s.lower() in PLACE_COMPOUNDS_L:
            return True
        # 2-word city / region from a place label (DatuPiang, BajaCalifornia already allowlisted)
        if all(w[0].isupper() and w.isalpha() and 2 <= len(w) <= 12 for w in words):
            return True
        return False
    return True


def is_place_compound(tag):
    s = (tag or "").lstrip("#")
    if s.lower() in PLACE_COMPOUNDS_L:
        return True
    words = camel_words(s)
    if not (2 <= len(words) <= 3) or len(s) > MAX_LEN:
        return False
    last = words[-1].lower()
    if last in _PLACE_SUFFIX:
        return True
    if len(words) == 2 and last in _LANDMARK_SUFFIX:
        return True
    return False


# ------------------------------------------------------------------------------------------------- lookup
_ADMIN_RX = None
# Demonyms -> country tag (Matt t384u: "Russian attacks ..." must carry #Russia). Capitalised words only, so "polish" the verb never fires.
_DEMONYM_SRC = """
Russia: Russian|Russians|Kremlin|Muscovite
Ukraine: Ukrainian|Ukrainians
Iran: Iranian|Iranians
Israel: Israeli|Israelis|IDF
USA: American|Americans
China: Chinese|Beijing
NorthKorea: North Korean|North Koreans|Pyongyang
SouthKorea: South Korean|South Koreans
Syria: Syrian|Syrians
Palestine: Palestinian|Palestinians|Hamas
Lebanon: Lebanese|Hezbollah
Yemen: Yemeni|Yemenis|Houthi|Houthis
Taiwan: Taiwanese
Venezuela: Venezuelan|Venezuelans
Mexico: Mexican|Mexicans
Canada: Canadian|Canadians
UK: British|Briton|Britons
France: French|Frenchman|Frenchmen|Frenchwoman
Germany: German|Germans
Japan: Japanese
India: Indian|Indians
Pakistan: Pakistani|Pakistanis
Turkey: Turkish|Turks
Sudan: Sudanese
Afghanistan: Afghan|Afghans|Taliban
Iraq: Iraqi|Iraqis
SaudiArabia: Saudi|Saudis
Egypt: Egyptian|Egyptians
Poland: Polish
Belarus: Belarusian|Belarusians
Cuba: Cuban|Cubans
Brazil: Brazilian|Brazilians
Argentina: Argentine|Argentinian|Argentinians
Colombia: Colombian|Colombians
Italy: Italian|Italians
Spain: Spanish
Netherlands: Dutch
Sweden: Swedish
Norway: Norwegian|Norwegians
Finland: Finnish
Denmark: Danish
Greece: Greek|Greeks
Ireland: Irish
Australia: Australian|Australians
NewZealand: New Zealander|New Zealanders
Nigeria: Nigerian|Nigerians
Ethiopia: Ethiopian|Ethiopians
Somalia: Somali|Somalis
Libya: Libyan|Libyans
Jordan: Jordanian|Jordanians
Qatar: Qatari|Qataris
Kuwait: Kuwaiti|Kuwaitis
Armenia: Armenian|Armenians
Azerbaijan: Azerbaijani|Azerbaijanis
Serbia: Serbian|Serbians
Philippines: Filipino|Filipinos
Indonesia: Indonesian|Indonesians
Vietnam: Vietnamese
Thailand: Thai
Myanmar: Burmese
Haiti: Haitian|Haitians
Peru: Peruvian|Peruvians
Chile: Chilean|Chileans
Ecuador: Ecuadorian|Ecuadorians
Moldova: Moldovan|Moldovans
Kazakhstan: Kazakh|Kazakhstani
Romania: Romanian|Romanians
Hungary: Hungarian|Hungarians
Czechia: Czech|Czechs
Portugal: Portuguese
Switzerland: Swiss
Austria: Austrian|Austrians
Belgium: Belgian|Belgians
SouthAfrica: South African|South Africans
"""
_DEMONYM = {}
for _ln in _DEMONYM_SRC.strip().splitlines():
    _t, _al = _ln.split(":", 1)
    for _a in _al.strip().split("|"):
        _DEMONYM[_a.strip()] = _t.strip()
_DEMONYM_NEXT_SKIP = (r"(?:Airlines?|Express|Samoa|Ocean|Revolution|Pie|Idol|Eagle|Football|Legion|Dream|Psycho|Beauty|Girl|Gothic|Pale|Reservations?|Affairs|Country|Territory|Columbia|"
                      r"Quarter|Open|fries|toast|Polynesia|Guiana|Riviera|Kiss|Dressing|Press|Bulldog|Shepherd|Army|cheese|Re|Harbor|Oven|Hollow|Delight|Bath|Coffee|Sandwich|Fork|Harlem|"
                      r"Springs|Fever|Lottery|New Year|Theatre|Theater|Whiskey|Setter|Sea|Wolfhound|Orthodox|yogurt|salad|Salad|restaurants?|food|cuisine|Cuisine)\b")
_DEMONYM_RX = re.compile(r"(?<![A-Za-z#@$.-])(" + "|".join(re.escape(k) for k in sorted(_DEMONYM, key=len, reverse=True)) + r")(?![A-Za-z]|\s+" + _DEMONYM_NEXT_SKIP + ")")
_DEMONYM_SKIP_CTX = re.compile(r"\b(?:Georgian)\s+(?:era|architecture)\b")


def demonym_tags(text):
    """Country tag bodies implied by demonyms / state bodies in running text, in order of appearance: 'Russian attacks' -> ['Russia']."""
    out = []
    for m in _DEMONYM_RX.finditer(text or ""):
        tag = _DEMONYM.get(m.group(1))
        if tag and tag not in out: out.append(tag)
    return out


# ---- origin phrases are not locations ("the other two men are from Australia and the Dominican Republic") -------------------------
# Hub story h-eea832683b272f (Dec 2 2026): ICE detains three men; the summary said two of them came from Australia and the Dominican
# Republic, so the story was placed in Australia and tagged #Australia #DominicanRepublic #Oceania. A country named as someone's origin
# is not where the event happened, so it is removed before any place is read (demonyms in the headline still earn their own tag).
_SPANISH_COUNTRY = ["República Dominicana", "Estados Unidos", "México", "España", "Canadá", "Brasil", "Perú", "Alemania", "Francia", "Rusia", "Ucrania", "Irán",
                    "Japón", "Panamá", "Haití", "Nicaragua", "Honduras", "Guatemala", "El Salvador", "Colombia", "Venezuela", "Cuba", "Ecuador", "Chile", "Argentina"]
_ORIGIN_RX = None


def _origin_rx():
    global _ORIGIN_RX
    if _ORIGIN_RX is None:
        names = {a for a in _country_map() if len(a) > 3 and a not in _TEXT_SKIP} | {n.lower() for n in _SPANISH_COUNTRY}
        names |= {"australia", "the dominican republic", "dominican republic", "the netherlands", "the philippines", "the united states"}
        alt = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
        ctry = r"(?:the\s+|la\s+|el\s+)?(?:%s)(?![A-Za-z])" % alt
        verb = (r"(?:(?:is|are|was|were|come|comes|came|coming|hail|hails|hailed|hailing|arrived|traveled|travelled|migrated|fled)\s+(?:originally\s+)?from"
                r"|natives?\s+of|citizens?\s+of|nationals?\s+of|born\s+in|originally\s+from|originating\s+(?:from|in)|"
                r"(?:son|es|eran|era|vienen|viene|proceden|procede)\s+de(?:l)?|originarios?\s+de(?:l)?|naturales?\s+de(?:l)?|nacidos?\s+en|ciudadanos?\s+de(?:l)?|nacionales?\s+de(?:l)?)")
        _ORIGIN_RX = re.compile(r"(?<![A-Za-z])" + verb + r"\s+" + ctry + r"(?:\s*(?:,\s*(?:and\s+)?|\s+and\s+|\s+y\s+|\s*&\s*)" + ctry + r")*", re.I)
    return _ORIGIN_RX


def strip_origin(text):
    """Remove 'are from <countries>' / 'son de <países>' style origin phrases so those countries are not read as places."""
    t = str(text or "")
    if not t: return t
    return _origin_rx().sub(" ", t)


def has_origin(text):
    return bool(text) and bool(_origin_rx().search(str(text)))


# US institutions that put a story in the United States on their own ("ICE detains ...").
_US_CUE_RX = re.compile(
    r"\bImmigration and Customs Enforcement\b|\bHomeland Security\b|\bBorder Patrol\b|\bU\.?S\.? Customs\b|\bSecret Service\b|\bWhite House\b|"
    r"\bDepartment of (?:Justice|Homeland Security|Defense|State|Education|Veterans Affairs)\b|\bSeguridad Nacional\b|\bServicio de Inmigraci[oó]n y Control de Aduanas\b|"
    r"\b(?:FBI|DEA|ATF|CBP|TSA|DHS|FEMA|NWS)\b|"
    r"\bICE\b(?=\s+(?:agents?|officers?|detain\w*|arrest\w*|raid\w*|custody|deport\w*|says|said|announce\w*|officials?|operation|enforcement|facility|detention|release\w*|apprehend\w*))|"
    r"(?<=[a-z]\s)\bICE\b(?=\s+(?:detain|arrest|deport|raid))|\bby ICE\b|\bwith ICE\b|\bto ICE\b")

_COUNTRY_RX = None
_COUNTRY_MAP_CACHE = None

def _admin_rx():
    global _ADMIN_RX
    if _ADMIN_RX is None:
        names = sorted((k for k, v in _ADMIN_NAME.items() if " " in k or (len(k) > 4 and not re.fullmatch(r"[a-z]{2}", k))),
                       key=len, reverse=True)
        _ADMIN_RX = re.compile(r"(?<![A-Za-z])(" + "|".join(re.escape(n) for n in names) + r")(?![A-Za-z])", re.I) if names else None
    return _ADMIN_RX

def _country_map():
    global _COUNTRY_MAP_CACHE
    if _COUNTRY_MAP_CACHE is not None:
        return _COUNTRY_MAP_CACHE
    raw = dict(COUNTRY)
    try:
        import wire_tags as WT
        raw.update(getattr(WT, "_COUNTRY", {}) or {})
    except Exception:
        pass
    m = dict(raw)
    for alias, tag in list(raw.items()):
        m.setdefault(_norm_key(alias), tag)
        m.setdefault(_norm_key(alias).replace(" ", ""), tag)
    _COUNTRY_MAP_CACHE = m
    return m


def _names_country(text, cc):
    """True when `text` itself spells the country tag `cc` (so "Rome, Italy" or a story that names Italy may keep Rome)."""
    names = [re.escape(a) for a, t in _country_map().items() if t == cc and len(a) > 2] + [re.escape(cc)]
    return bool(re.search(r"(?<![A-Za-z])(?:" + "|".join(names) + r")(?![A-Za-z])", text or "", re.I))


def _country_rx():
    global _COUNTRY_RX
    if _COUNTRY_RX is None:
        cmap = _country_map()
        cnames = sorted((a for a in cmap if a not in _TEXT_SKIP and len(a) > 3), key=len, reverse=True)
        _COUNTRY_RX = re.compile(r"(?<![A-Za-z.])(" + "|".join(re.escape(n) for n in cnames) + r")(?![A-Za-z])", re.I) if cnames else None
    return _COUNTRY_RX


def _known_city(name):
    try:
        import wire_tags as WT
        hit = (getattr(WT, "_CITY", {}) or {}).get((name or "").strip().lower())
        if hit:
            return hit          # (pascal_name, country_tag, state_tag)
    except Exception:
        pass
    return None


def expand_admin(token, allow_ambiguous=False):
    """Expand a state/province token ('CO', 'Colo.', 'Colorado', 'B.C.') to its CamelCase tag, or None."""
    raw = str(token or "").strip()
    if not raw:
        return None
    # D.C. / DC
    if re.fullmatch(r"D\.?C\.?", raw, re.I):
        return "DC"
    key = _norm_key(raw)
    compact = key.replace(" ", "")
    # 2-letter abbreviation (must be uppercase in the source, except we already required that at the call site)
    if re.fullmatch(r"[A-Za-z]{2}", raw.replace(".", "")):
        code = raw.replace(".", "").upper()
        if not allow_ambiguous and code in AMBIGUOUS_ABBR and not raw.isupper():
            return None
        if code in US_STATES:
            return US_STATES[code]
        if code in CA_PROVINCES:
            return CA_PROVINCES[code]
    if compact in _ADMIN_NAME:
        return _ADMIN_NAME[compact]
    if key in _ADMIN_NAME:
        return _ADMIN_NAME[key]
    if key in _UK_NATIONS:
        return _UK_NATIONS[key]
    return None


def _country_of(part, running_text=False):
    key = _norm_key(part)
    if not key:
        return None
    if running_text and (key in _TEXT_SKIP or len(key) <= 2):
        return None
    cmap = _country_map()
    if key in cmap:
        if running_text and key in _TEXT_SKIP:
            return None
        return cmap[key]
    compact = key.replace(" ", "")
    # also accept the canonical tag itself ("United States" already handled; "USA")
    for alias, tag in cmap.items():
        if alias == key or alias.replace(" ", "") == compact or tag.lower() == compact:
            if running_text and alias in _TEXT_SKIP:
                return None
            return tag
    return None


def _kind_of_admin(tag):
    low = (tag or "").lower()
    if low in US_STATE_TAGS or low == "dc" or low in {US_STATES[c].lower() for c in ("PR", "GU", "VI", "AS", "MP")}:
        return "state"
    if low in CA_PROVINCE_TAGS:
        return "province"
    if low in {v.lower() for v in _UK_NATIONS.values()}:
        return "state"
    return "admin"


def implied_country(state_tag):
    low = (state_tag or "").lower()
    if low in US_STATE_TAGS or low in {"dc", "puertorico", "guam", "usvirginislands", "americansamoa", "marianas"}:
        return "USA"
    if low in CA_PROVINCE_TAGS:
        return "Canada"
    if low in {v.lower() for v in _UK_NATIONS.values()}:
        return "UK"
    return None



# ------------------------------------------------------------------------------------------------- NWS forecast offices
# Matt (t458u): never tag the issuing office city (Lake Charles, LA is not in a Jasper / Tyler, TX warning).
_NWS_OFFICES_CACHE = None
_BY_NWS_RX = re.compile(
    r"\b(?:by|from)\s+NWS\s+([A-Za-z./' -]+?)(?:,\s*|\s+)([A-Z]{2})\b", re.I)
_NWS_IN_RX = re.compile(
    r"\b(?:(?:the\s+)?National Weather Service(?:\s+office)?|NWS)\s+in\s+([A-Za-z./' -]+?)(?:,\s*|\s+)([A-Z]{2})\b", re.I)
# Live Wire titles: "Tornado Warning for ... Mississippi, USA, AL until 10:00PM CST"
# The 2-letter code after USA is the issuing office state when the warned area already named a different state.
_TRAILING_OFFICE_ST_RX = re.compile(
    r",\s*USA,\s*([A-Z]{2})(?=\s+(?:until|through|by\s+NWS)\b)", re.I)


def nws_office_table():
    """[(city name, state code or '', CityTag, StateTag or ''), ...] from the bundled NWS office list, longer names first."""
    global _NWS_OFFICES_CACHE
    if _NWS_OFFICES_CACHE is not None:
        return _NWS_OFFICES_CACHE
    out, seen = [], set()
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "heatmap_data", "nws_zones.json")

    def add(city, st):
        city = re.sub(r"^NWS\s+", "", (city or "").strip(" ,.-"), flags=re.I).strip()
        if not city or city.lower() in _GENERIC_WORDS or len(city) < 3:
            return
        tag = pascal(city)
        st_tag = US_STATES.get(st, "") if st else ""
        if not st_tag and st:
            st_tag = expand_admin(st, allow_ambiguous=True) or ""
        if not tag or not _legal(tag):
            return
        key = (tag.lower(), (st_tag or "").lower())
        if key in seen:
            return
        seen.add(key)
        out.append((city, st or "", tag, st_tag or ""))

    try:
        with open(path, encoding="utf-8") as f:
            offices = (json.load(f) or {}).get("offices") or {}
        for label in offices.values():
            lab = re.sub(r"^NWS\s+", "", str(label).strip(), flags=re.I).strip()
            m = re.match(r"^(.+?),\s*([A-Z]{2})$", lab)
            if m:
                add(m.group(1), m.group(2)); continue
            m = re.match(r"^(.+?),\s*([A-Za-z .]+)$", lab)
            if m and expand_admin(m.group(2).strip(), allow_ambiguous=True):
                st = expand_admin(m.group(2).strip(), allow_ambiguous=True)
                code = next((c for c, tag in US_STATES.items() if tag == st), "")
                add(m.group(1), code); continue
            if "/" in lab and "," not in lab:
                for part in lab.split("/"):
                    add(part, "")
                continue
    except (OSError, ValueError):
        out = []
    out.sort(key=lambda row: -len(row[0]))
    _NWS_OFFICES_CACHE = out
    return out


def parse_nws_offices(text):
    """Issuing-office (city_tag, state_tag) mentions in title/body, in encounter order."""
    text = text or ""
    found, seen = [], set()

    def add(city_raw, st_raw):
        city = re.sub(r"^(?:NWS|National Weather Service)\s+", "", (city_raw or "").strip(" ,."), flags=re.I).strip()
        if not city or city.lower() in _GENERIC_WORDS:
            return
        tag = pascal(city)
        st = expand_admin(st_raw, allow_ambiguous=True) if st_raw else None
        if not st:
            for c, code, t, st_tag in nws_office_table():
                if c.lower() == city.lower() or t.lower() == tag.lower():
                    st = st_tag
                    tag = t
                    break
        if not tag or not _legal(tag):
            return
        key = tag.lower()
        if key in seen:
            return
        seen.add(key)
        found.append((tag, st))

    for rx in (_BY_NWS_RX, _NWS_IN_RX):
        for m in rx.finditer(text):
            add(m.group(1), m.group(2))
    for city, st, tag, st_tag in nws_office_table():
        rx = re.compile(r"\b(?:NWS|National Weather Service(?:\s+office)?)\s+" + re.escape(city) + r"\b", re.I)
        if rx.search(text):
            if tag.lower() not in seen:
                seen.add(tag.lower())
                found.append((tag, st_tag))
    # Trailing ", USA, ST until/through" office state, only when the copy already named a different state.
    named_states = set()
    rx = _admin_rx()
    if rx:
        for m in rx.finditer(text):
            st = expand_admin(m.group(1), allow_ambiguous=True)
            if st:
                named_states.add(st)
    for m in _TRAILING_OFFICE_ST_RX.finditer(text):
        st = expand_admin(m.group(1), allow_ambiguous=True)
        if st and named_states and st not in named_states:
            # no office city in this form; keep a dummy so the state can be excluded
            key = (st or "").lower()
            if key and key not in seen:
                seen.add(key)
                found.append(("", st))
            # also remember office cities in that state so stale #Mobile tags drop
            for city, _code, tag, st_tag in nws_office_table():
                if st_tag == st and tag.lower() not in seen:
                    seen.add(tag.lower())
                    found.append((tag, st))
    return found


def strip_nws_office(text):
    """Drop 'by NWS Lake Charles LA' / 'National Weather Service in Pueblo, CO' so the office is not a place."""
    t = text or ""
    if not t:
        return ""
    t = _BY_NWS_RX.sub(" ", t)
    t = _NWS_IN_RX.sub(" ", t)
    def _named_states(s):
        out = set()
        rx = _admin_rx()
        if rx:
            for m in rx.finditer(s):
                st = expand_admin(m.group(1), allow_ambiguous=True)
                if st:
                    out.add(st)
        return out
    named = _named_states(_TRAILING_OFFICE_ST_RX.sub(" ", t))
    def _drop_office_st(m):
        st = expand_admin(m.group(1), allow_ambiguous=True)
        if st and named and st not in named:
            return ", USA"
        return m.group(0)
    t = _TRAILING_OFFICE_ST_RX.sub(_drop_office_st, t)
    for city, st, _tag, _st in nws_office_table():
        t = re.sub(
            r"\b(?:NWS|National Weather Service(?:\s+office)?)\s+" + re.escape(city) + r"(?:,?\s+" + re.escape(st) + r")?\b",
            " ", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip()


# ------------------------------------------------------------------------------------------------- extraction
def _strip_part(p):
    p = _PLACE_PREFIX.sub("", str(p or "").strip())
    p = re.sub(r"^(?:the\s+)+", "", p, flags=re.I)
    # "West Coast of Sumatra", "east Coast of Aomori Prefecture"
    p = re.sub(r"^(?:north|south|east|west|northern|southern|eastern|western|central)?\s*(?:coast|coastal)\s+of\s+", "", p, flags=re.I)
    p = _ELEVATION.sub("", p)
    p = re.sub(r"\b\d[\d,]*(?:\.\d+)?\s*(?:ft|feet|m|meters?|km|mi|miles)?\b", "", p, flags=re.I)
    p = re.sub(r"\s+(?:prefecture|province|region)$", "", p, flags=re.I)
    # "Kermadec Islands" -> Kermadec. Keep "North Island" / "Solomon Islands" as compounds.
    if re.search(r"\s+Islands?$", p, re.I) and _norm_key(p) not in {"solomon islands", "cayman islands", "marshall islands", "cook islands", "faroe islands", "canary islands", "north island", "south island"}:
        left = re.sub(r"\s+Islands?$", "", p, flags=re.I)
        if left.lower() not in _GENERIC_WORDS and len(left) >= 4:
            p = left
    p = re.sub(r"\s+", " ", p).strip(" \t-–,;:/")
    return p


def _split_label(label):
    """Comma- and slash-separated place fragments, with distance / elevation prefixes stripped."""
    lab = re.sub(r"\s+", " ", str(label or "")).strip()
    if lab.lower() in _NOLOC:
        return []
    out = []
    for chunk in re.split(r"[;,]", lab):
        for bit in re.split(r"[/|]", chunk):
            bit = _strip_part(bit)
            if bit and bit.lower() not in _NOLOC:
                out.append(bit)
    return out


def _add(bucket, tag, role):
    if not tag:
        return
    t = PLACE_COMPOUNDS_L.get(tag.lower(), tag)
    if not _legal(t):
        return
    bucket.append((t, role))


def _from_label(label):
    """Structured hits from a stored place label (city, state, country, extras)."""
    parts = _split_label(label)
    if not parts:
        return []
    # Washington, DC / Washington D.C.
    lab = re.sub(r"\s+", " ", str(label or "")).strip()
    if re.match(r"^washington,?\s*(?:d\.?c\.?)(?:,?\s*(?:usa|us|united states))?$", lab, re.I):
        return [("WashingtonDC", "city"), ("DC", "state"), ("USA", "country")]
    country = state = None
    extra_states = []
    rest = []
    for i, p in enumerate(parts):
        uk = _UK_NATIONS.get(_norm_key(p))
        if uk and len(parts) > 1:
            state = state or uk
            country = country or "UK"
            continue
        c = _country_of(p, running_text=False)
        if c and (i == len(parts) - 1 or c in ("USA", "UK", "Canada") or len(parts) == 1):
            if not country:
                country = c
            continue
        # 2-letter / full state only when this looks like an admin slot (not the first city slot, unless alone)
        allow_abbr = p.isupper() or expand_admin(p, allow_ambiguous=True) in (US_STATES.get(p.upper()), CA_PROVINCES.get(p.upper())) or expand_admin(p)
        adm = None
        if re.fullmatch(r"[A-Z]{2}", p) or re.fullmatch(r"D\.?C\.?", p, re.I):
            adm = expand_admin(p, allow_ambiguous=True)
        else:
            adm = expand_admin(p, allow_ambiguous=True)
        if adm and (i != 0 or len(parts) == 1):
            if not state:
                state = adm
                continue
            if adm == state:
                continue
            extra_states.append(adm)
            continue
        rest.append(p)
    hits = []
    # rest: every city / county in the coverage label (Jasper and Tyler from "Jasper, TX; Tyler, TX")
    extras_src = []

    def _add_place_part(part, role_if_city="city"):
        known = _known_city(part)
        if known:
            _add(hits, known[0], role_if_city)
            return
        county = _COUNTY_RX.search(part)
        land = _LANDMARK_RX.search(part)
        if county and not re.search(r"\b(national|weather|service)\b", part, re.I):
            _add(hits, pascal(county.group(1) + " County"), "extra")
        elif land and land.group(1).lower() not in _GENERIC_WORDS:
            _add(hits, pascal(land.group(1) + " " + land.group(2).rstrip("s")), "extra")
        else:
            city = pascal(part)
            if city and city.lower() not in {x.lower() for x in (state, country) if x} and _legal(city):
                if len(camel_words(city)) <= 2:
                    _add(hits, city, role_if_city)

    if rest:
        _add_place_part(rest[0], "city")
        extras_src = rest[1:]
    if state and not country:
        country = implied_country(state)
    if state:
        _add(hits, state, "state" if _kind_of_admin(state) != "province" else "province")
    for st in extra_states:
        _add(hits, st, "state" if _kind_of_admin(st) != "province" else "province")
        if not country:
            country = implied_country(st)
    if country:
        _add(hits, country, "country")
    for p in extras_src:
        _add_place_part(p, "city")
        _collect_places(p, hits, from_label=True)
    # also pull counties / landmarks out of every original part (zone names)
    for p in parts:
        _collect_places(p, hits, from_label=True)
    return hits


def _collect_places(text, hits, from_label=False):
    if not text:
        return
    for m in _COUNTY_RX.finditer(text):
        if re.search(r"\b(national|weather|service|department)\b", m.group(0), re.I):
            continue
        _add(hits, pascal(m.group(1) + " County"), "extra")
    for m in _LANDMARK_RX.finditer(text):
        first = m.group(1)
        if first.lower() in _GENERIC_WORDS or first.lower() in {"national", "coastal", "pacific", "atlantic"}:
            continue
        tag = pascal(first + " " + m.group(2).rstrip("s"))
        if _legal(tag):
            _add(hits, tag, "extra")
        else:
            one = pascal(first)
            if _legal(one) and one.lower() not in _GENERIC_WORDS:
                _add(hits, one, "extra")
    key = _norm_key(text)
    if key in _REGIONS:
        _add(hits, _REGIONS[key], "extra")
    # leftover single significant token from a short label part (Arctic from "Western US Arctic Offshore")
    if from_label:
        words = re.findall(r"[A-Za-z]{3,}", text)
        for w in words:
            lw = w.lower()
            if lw in _REGIONS:
                _add(hits, _REGIONS[lw], "extra")
            elif lw in _GENERIC_WORDS or lw in {"offshore", "western", "united", "states"}:
                continue


def _is_said_name(text, start, end):
    """True when the match is the subject of said/told — 'New York said Tuesday', not a place mention."""
    return bool(_SAID_RX.match(text[end:end + 20] if end is not None else ""))


def _from_text(text, label_cc=None):
    """All City, ST / in City ST / known-city / full state / country / county / landmark hits in title+body."""
    if not text:
        return []
    hits = []
    text = strip_origin(text)
    if _US_ALIAS_RX.search(text) or _US_CUE_RX.search(text):
        _add(hits, "USA", "country")
    # "in Fairbanks AK" / "in Pueblo, CO" first (strong context, including ambiguous abbrev)
    for m in _IN_CITY_ADMIN.finditer(text):
        city, adm = m.group(1), m.group(2)
        if city.lower() in _GENERIC_WORDS:
            continue
        st = expand_admin(adm, allow_ambiguous=True)
        if not st:
            continue
        known = _known_city(city)
        _add(hits, (known[0] if known else pascal(city)), "city")
        role = "province" if _kind_of_admin(st) == "province" else "state"
        _add(hits, st, role)
        cc = implied_country(st) or (known[1] if known else None)
        if cc:
            _add(hits, cc, "country")
    # "Pueblo, CO" / "Toronto, ON" / "Paris, France" (comma is the signal; includes ambiguous abbrev when uppercase)
    for m in _CITY_ADMIN.finditer(text):
        city, adm = m.group(1), m.group(2)
        if city.lower() in _GENERIC_WORDS:
            continue
        st = None
        if re.fullmatch(r"D\.?C\.?", adm, re.I) or re.fullmatch(r"[A-Z]{2}", adm):
            st = expand_admin(adm, allow_ambiguous=True)
        else:
            st = expand_admin(adm, allow_ambiguous=True) or None
        if st:
            known = _known_city(city)
            _add(hits, (known[0] if known else pascal(city)), "city")
            role = "province" if _kind_of_admin(st) == "province" else "state"
            _add(hits, st, role)
            cc = implied_country(st) or (known[1] if known else None)
            if cc:
                _add(hits, cc, "country")
            continue
        cc = _country_of(adm, running_text=False)
        if cc:
            known = _known_city(city)
            _add(hits, (known[0] if known else pascal(city)), "city")
            if known and known[2]:
                _add(hits, known[2], "state" if _kind_of_admin(known[2]) != "province" else "province")
            _add(hits, cc, "country")
    # "Jasper and Tyler in Texas" (coverage named in the copy, no comma)
    for m in re.finditer(
        r"\b([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})?)\s+and\s+([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})?)\s+in\s+([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})?)\b",
        text):
        a, b, region = m.group(1), m.group(2), m.group(3)
        if a.lower() in _GENERIC_WORDS or b.lower() in _GENERIC_WORDS:
            continue
        st = expand_admin(region, allow_ambiguous=True)
        if not st:
            continue
        for city in (a, b):
            known = _known_city(city)
            _add(hits, (known[0] if known else pascal(city)), "city")
        role = "province" if _kind_of_admin(st) == "province" else "state"
        _add(hits, st, role)
        cc = implied_country(st)
        if cc:
            _add(hits, cc, "country")
    # known cities mentioned by name
    try:
        import wire_tags as WT
        rx = getattr(WT, "_CITY_RX", None)
        if rx:
            for m in rx.finditer(text):
                if _is_said_name(text, m.start(), m.end()):
                    continue
                nm, cc, st = WT._CITY[m.group(1).lower()]
                if label_cc and cc and cc != label_cc and not _names_country(text, cc):
                    continue   # "Birmingham, AL, USA" must not become #England, "Rome, GA" must not become #Italy, "Melbourne, FL" must not become #Australia
                _add(hits, nm, "city")
                if st:
                    already = {t for t, r in hits if r in ("state", "province")}
                    # "Kansas City, KS" already has #Kansas from the admin slot; do not also invent the
                    # gazetteer's default #Missouri for the larger Kansas City, Missouri.
                    if not (already and st not in already):
                        _add(hits, st, "state" if _kind_of_admin(st) != "province" else "province")
                if cc:
                    _add(hits, cc, "country")
    except Exception:
        pass
    # full state / province names in running text (not 2-letter codes)
    # longer names first so "New York" wins over nothing, "West Virginia" over "Virginia" as a substring — word boundaries handle that
    rx = _admin_rx()
    if rx:
        for m in rx.finditer(text):
            if _is_said_name(text, m.start(), m.end()):
                continue
            # "Kansas City" / "Michigan City" / "Nevada City": the state name is only the first
            # word of a compound city, not a mention of the state itself (Matt t456u).
            if re.match(r"\s+City\b", text[m.end():], re.I):
                continue
            st = expand_admin(m.group(1), allow_ambiguous=True)
            if st:
                role = "province" if _kind_of_admin(st) == "province" else "state"
                _add(hits, st, role)
                cc = implied_country(st)
                if cc:
                    _add(hits, cc, "country")
    # countries in running text (skip short/ambiguous aliases)
    rx = _country_rx()
    if rx:
        for m in rx.finditer(text):
            cc = _country_of(m.group(1), running_text=True)
            if cc:
                _add(hits, cc, "country")
    for cc in demonym_tags(text):                                  # "Russian attacks" -> #Russia (Matt t384u)
        if _legal(cc):
            _add(hits, cc, "country")
    _collect_places(text, hits, from_label=False)
    # named regions
    for key, tag in _REGIONS.items():
        if re.search(r"(?<![A-Za-z])" + re.escape(key) + r"(?![A-Za-z])", text, re.I):
            _add(hits, tag, "extra")
    return hits


def _dedupe(hits):
    """Keep first occurrence of each tag; prefer city > state/province > country > extra when merging roles."""
    rank = {"city": 0, "state": 1, "province": 1, "country": 2, "admin": 1, "extra": 3}
    best = {}
    order = []
    for tag, role in hits:
        k = tag.lower()
        if k not in best:
            best[k] = (tag, role)
            order.append(k)
        else:
            if rank.get(role, 9) < rank.get(best[k][1], 9):
                best[k] = (tag, role)
    # city, state, country first (primary ones: the first of each role), then remaining extras in encounter order
    primary, extras = [], []
    seen_role = set()
    used = set()
    for role in ("city", "state", "province", "admin", "country"):
        for k in order:
            tag, r = best[k]
            if r == role and role not in seen_role and (role not in ("province", "admin", "state") or "state" not in seen_role):
                # if we already have a state, skip a later province as primary (and vice versa) — actually a story can have both;
                # keep the first admin as primary "state" slot, later admins go to extras... but two-state stories need both as discussed.
                primary.append(tag)
                seen_role.add("state" if role in ("state", "province") else role)
                used.add(k)
                break
    for k in order:
        if k not in used:
            extras.append(best[k][0])
            used.add(k)
    return primary, extras


def extract(label="", title="", body=""):
    """All distinct location hashtag bodies, ordered City → State/Province → Country, then other discussed places."""
    core, extras = core_and_extras(label, title, body)
    return core + extras


def location_tags(label="", text="", region_key=""):
    """Wire-facing list of location tag bodies (no #). Falls back to a region tag, then Global. Never #Listed."""
    tags = extract(label, text, "")
    if len(tags) < 2 and region_key:
        rk = {"na": "NorthAmerica", "la": "LatinAmerica", "eu": "Europe", "me": "MiddleEast",
              "af": "Africa", "as": "Asia", "oc": "Oceania"}.get(region_key or "")
        if rk and rk.lower() not in {t.lower() for t in tags} and _legal(rk):
            tags.append(rk)
    tags = [t for t in tags if _legal(t)]
    return tags or ["Global"]


# ------------------------------------------------------------------------------------------------- injection
_GENERIC_FILLER = {
    "breakingnews", "worldnews", "news", "alert", "headlines", "marketalert", "global", "developing",
    "update", "updates", "today", "trending", "newsalert", "inthenews",
    "weather", "stormwatch", "storm",
}



def core_and_extras(label="", title="", body=""):
    """((city, state/province, country) core tags, extra discussed-place tags). Missing slots omitted.

    NWS forecast-office cities (Lake Charles, Pueblo, Fairbanks, Melbourne, ...) are never tagged
    unless the coverage label itself names that city. The office state is used only when the
    warned area does not already name a state (so a Texas warning issued by NWS Lake Charles, LA
    stays #Texas, never #Louisiana; a Colorado zone issued by NWS Pueblo still gets #Colorado).
    """
    offices = parse_nws_offices(" ".join(x for x in (title or "", body or "") if x))
    text = " ".join(x for x in (strip_nws_office(title or ""), strip_nws_office(body or "")) if x)
    hits = []
    lab = _from_label(label)
    hits.extend(lab)
    label_cc = next((t for t, r in lab if r == "country"), "?" if lab else None)   # "?": the label names a place but no country, so a city table must not invent one
    hits.extend(_from_text(text, label_cc))
    # "Haines Borough and Klukwan, USA, AK through Dec 6": the code after USA is the
    # coverage state when the copy has not already named a different state.
    have_state = any(r in ("state", "province") for _t, r in hits)
    if not have_state:
        raw = " ".join(x for x in (title or "", body or "") if x)
        for m in _TRAILING_OFFICE_ST_RX.finditer(raw):
            st = expand_admin(m.group(1), allow_ambiguous=True)
            if st:
                _add(hits, st, "state" if _kind_of_admin(st) != "province" else "province")
                cc = implied_country(st)
                if cc:
                    _add(hits, cc, "country")
                break
    have_state = any(r in ("state", "province") for _t, r in hits)
    if not have_state:
        for _city, st in offices:
            if st:
                _add(hits, st, "state" if _kind_of_admin(st) != "province" else "province")
                cc = implied_country(st)
                if cc:
                    _add(hits, cc, "country")
                break
    core, extras = _dedupe(hits)
    office_cities = {t.lower() for t, _st in offices if t}
    office_states = {st.lower() for _t, st in offices if st}
    if offices:
        office_cities |= {tag.lower() for _c, _code, tag, _stg in nws_office_table() if tag}
    coverage = {t.lower() for t, _r in lab}
    coverage_states = {t.lower() for t, r in lab if r in ("state", "province")}
    def _keep(tag):
        tl = tag.lower()
        if tl in coverage:
            return True
        if tl in office_cities:
            return False
        # Drop the office state only when the warned area already named a different state.
        # When the zone label has no state, the office state is the fallback (#Colorado for NWS Pueblo).
        if tl in office_states and coverage_states and tl not in coverage_states:
            return False
        return True
    core = [t for t in core if _keep(t)]
    extras = [t for t in extras if _keep(t)]
    # Coverage-label cities and counties stay in core so #WeatherAlert cannot crowd out #Tyler.
    # Order: cities first (Jasper, Tyler), then state and country.
    promoted, leftover = [], []
    for t in extras:
        (promoted if t.lower() in coverage else leftover).append(t)
    if not promoted:
        return core, leftover
    def is_admin(tag):
        if tag.lower() in US_STATE_TAGS or tag.lower() in {v.lower() for v in CA_PROVINCES.values()}:
            return True
        if expand_admin(tag, allow_ambiguous=True):
            return True
        return bool(_country_of(tag, running_text=False))
    insert_at = 0
    for i, tag in enumerate(core):
        if is_admin(tag):
            insert_at = i
            break
        insert_at = i + 1
    return core[:insert_at] + promoted + core[insert_at:], leftover


def ensure_location_tags(tags, label="", title="", body="", keep=0, max_hashtags=MAX_HASHTAGS):
    """Insert missing city / state / country (and extra discussed places) after the first `keep` tokens.

    Order of the non-required block: City → State/Province → Country → additional places → other tags.
    Never drops the first `keep` tokens (required finance tags), a $CASHTAG, or the core city/state/country
    tags. Generic fillers, then tags subsumed by a longer place compound (#Monument vs #MonumentRidge),
    then extra places / other tags, shed from the end when the budget is tight. Never emits #Latest or #Listed.
    """
    core, extras = core_and_extras(label, title, body)

    def hashed(t):
        t = str(t or "")
        if t.startswith("$") or t.startswith("#"):
            return t
        return "#" + t

    incoming = [hashed(t) if not str(t).startswith("$") else t for t in (tags or [])]
    incoming = [t for t in incoming if not (t.startswith("#") and t[1:].lower() in {"latest", "listed", "notlisted"})]
    # Never keep a stale NWS forecast-office city (#LakeCharles, #Fairbanks, #Pueblo) unless the coverage label names it.
    offices = parse_nws_offices(" ".join(x for x in (title or "", body or "") if x))
    office_l = set()
    for t, st in offices:
        if t:
            office_l.add(("#" + t).lower())
        if st:
            office_l.add(("#" + st).lower())
    if offices:
        for _c, _code, tag, _stg in nws_office_table():
            if tag:
                office_l.add(("#" + tag).lower())
    lab_hits = _from_label(label)
    coverage_l = {("#" + t).lower() for t, _r in lab_hits}
    coverage_states = {("#" + t).lower() for t, r in lab_hits if r in ("state", "province")}
    # Prefer states already in the extracted core (Mississippi from the title) over the
    # label alone, which may only say "3 counties in Southeast Mississippi, USA".
    def _is_state_tag(tag):
        body = tag.lstrip("#")
        return body.lower() in US_STATE_TAGS or bool(expand_admin(body, allow_ambiguous=True))
    core_states = {("#" + t).lower() for t in core if _is_state_tag(t)}
    known_states = coverage_states | core_states
    if not known_states:
        for _t, st in offices:
            if st:
                office_l.discard(("#" + st).lower())
    else:
        for _t, st in offices:
            if st and ("#" + st).lower() in known_states:
                office_l.discard(("#" + st).lower())
    coverage_l |= coverage_states
    incoming = [t for t in incoming if not t.startswith("#") or t.lower() not in office_l or t.lower() in coverage_l]
    # never keep a raw 2-letter admin code (#CO / #AK); the full name is injected in core
    def _is_raw_admin(t):
        body = t.lstrip("#")
        return t.startswith("#") and re.fullmatch(r"[A-Z]{2}", body) and body not in _ACR_OK and (body in US_STATES or body in CA_PROVINCES)
    incoming = [t for t in incoming if not _is_raw_admin(t)]

    keep_n = max(0, int(keep or 0))
    head = incoming[:keep_n]
    head_l = {t.lower() for t in head}

    placed_core, placed_extra = [], []
    used = set(head_l)
    for t in core:
        h = hashed(t)
        if h.lower() not in used and _legal(t):
            placed_core.append(h); used.add(h.lower())
    for t in extras:
        h = hashed(t)
        if h.lower() not in used and _legal(t):
            placed_extra.append(h); used.add(h.lower())
    rest = [t for t in incoming[keep_n:] if t.lower() not in used]

    def is_cash(t): return str(t).startswith("$")
    def is_hash(t): return str(t).startswith("#")
    def is_core(t): return t.lstrip("#").lower() in {x.lower() for x in core}
    def is_filler(t): return t.lstrip("#").lower() in _GENERIC_FILLER
    def is_extra(t): return t.lstrip("#").lower() in {x.lower() for x in extras}

    def subsumed(t, pool):
        """#Monument is absorbed by #MonumentRidge, but #Crime is not absorbed by #CrimeNews."""
        body = t.lstrip("#")
        if not body or is_cash(t):
            return False
        for o in pool:
            if o.lower() == t.lower() or is_cash(o):
                continue
            if not is_place_compound(o) and not is_core(o) and not is_extra(o):
                continue
            words = camel_words(o.lstrip("#"))
            if len(words) >= 2 and body.lower() in {w.lower() for w in words}:
                return True
        return False

    # Drop shorter tags that are already a word inside a longer place compound (#Monument vs #MonumentRidge)
    pool = placed_core + placed_extra + rest
    rest = [t for t in rest if not subsumed(t, pool)]
    placed_extra = [t for t in placed_extra if not subsumed(t, placed_core + placed_extra + rest)]

    out, seen = [], set()
    for t in list(head) + placed_core + placed_extra + rest:
        k = t.lower()
        if k in seen:
            continue
        seen.add(k); out.append(t)

    def n_hash(xs): return sum(1 for t in xs if is_hash(t))

    while n_hash(out) > max_hashtags and len(out) > keep_n:
        idx = next((i for i in range(len(out) - 1, keep_n - 1, -1)
                    if is_hash(out[i]) and is_filler(out[i]) and not is_core(out[i]) and not is_cash(out[i])), None)
        if idx is None:
            idx = next((i for i in range(len(out) - 1, keep_n - 1, -1)
                        if is_hash(out[i]) and subsumed(out[i], out) and not is_core(out[i])), None)
        if idx is None:
            idx = next((i for i in range(len(out) - 1, keep_n - 1, -1)
                        if is_hash(out[i]) and is_extra(out[i]) and not is_core(out[i]) and not is_cash(out[i])), None)
        if idx is None:
            # drop the least title-relevant leftover (so #Stablecoins beats a generic #CryptoRegulation lead)
            def _fin_allow():
                try:
                    import x_tag_guard as XG
                    return set(XG.FINANCE_ALLOW_L)
                except Exception:
                    return set()
            fin_l = _fin_allow()
            def is_fin(t):
                return t.lstrip("#").lower() in fin_l
            def relevance(t):
                blob = " ".join(x for x in (title, body, label) if x).lower()
                return sum(1 for w in camel_words(t.lstrip("#")) if len(w) > 3 and w.lower() in blob)
            candidates = [i for i in range(len(out) - 1, keep_n - 1, -1)
                          if is_hash(out[i]) and not is_core(out[i]) and not is_cash(out[i])]
            if candidates:
                # drop non-finance first, then the least title-relevant finance extra
                non_fin = [i for i in candidates if not is_fin(out[i])]
                idx = (non_fin[0] if non_fin else min(candidates, key=lambda i: (relevance(out[i]), -i)))
        if idx is None:
            break
        out.pop(idx)
    return out
