"""Subcategory share art (Matt, Dec 3-4 2026, pt424u; go 2:27 AM ET Dec 4).

A story's share image used to be picked from its TOPIC only (topic_og.pick_variant), and the 10 Weather cards are ten different
hazards, so a flood could get the wildfire card and a wildfire the snow card. This module adds a subcategory layer:

    topic (wire_timeline.cat_key, unchanged)  ->  subcategory (classify(), below)  ->  variant (sha1 hash)  ->  image

* Art lives in topic_sub_assets/<topic>/<sub>/NN.jpg.b64: 1200x630 full-bleed JPEG (base64 text, like every other catalog in this
  repo), NO baked-in text and NO logo, subject centred so a 1:1 centre crop still reads. Served as /og/topic/<topic>/<sub>/<NN>.jpg.
* The router only ever reads the classified subcategory's own folder, so a flood story can never be handed a wildfire file.
* A headline that names two incompatible hazards (fire + flood, fire + snow, heat + snow ...) gets the neutral "general" set.
* No match, or a topic with no subcategory art yet: None, and the caller keeps the legacy topic card (never the b logo).
* Kill switch: BN_OG_SUB=0 (Render env var) returns None everywhere, so every story falls back to the legacy topic cards.
"""
from __future__ import annotations

import base64, hashlib, os, re, threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "topic_sub_assets"
VERSION = "20261204-sub5"
SITE = "https://blackout.network"
URL_PREFIX = "/og/topic/"
_SLUG = re.compile(r"^[a-z][a-z0-9]{1,23}$")

_I = re.I
def _r(p):
    return re.compile(p, _I)

# Words that mean the headline is sport / politics, not a hazard ("Hurricanes coach", "landslide victory", "Lightning beat ...").
_SPORT = _r(r"\b(nhl|nfl|nba|mlb|mls|ncaa|coach\w*|defenseman|quarterback|playoffs?|roster|season opener|beat|beats|defeat\w*|"
            r"vs\.?|score[sd]?|goalie|touchdown|innings?|draft pick|wins?|won|win over|losing streak|winning streak|senior day|"
            r"rugby|football|basketball|baseball|soccer|hockey|tennis|golf|stadium|fans)\b")
_POLL = _r(r"\b(election|electoral|vote[sd]?|voters|ballot|poll(s|ing)?|victory|wins?|won|seats?|landslide (win|victory|defeat))\b")

# (sub, require, forbid). Order = priority when several compatible subs match.
WEATHER = (
    ("tornado", _r(r"\b(tornado\w*|twisters?|funnel clouds?|waterspouts?)\b"), _SPORT),
    ("tropical", _r(r"\b(hurricanes?|typhoons?|cyclones?|tropical (storm|depression|system|cyclone|weather|outlook|wave)|storm surge)\b"), _SPORT),
    ("flood", _r(r"\b(flood\w*|flash[- ]flood\w*|inundat\w*|overflow\w*|levees?|swollen rivers?|high water|deluge|torrential|"
                 r"heavy rain\w*|downpours?|monsoon)\b"), None),
    ("wildfire", _r(r"\b(wild ?fires?|brush ?fires?|bush ?fires?|forest ?fires?|grass ?fires?|vegetation fires?|red flag|"
                    r"fire weather|fire danger|acres|containment|fires?|blazes?)\b"), None),
    ("winter", _r(r"\b(snow\w*|blizzards?|ice storms?|freez\w+|frost\w*|sleet|wind chill|winter (storm|weather)|cold (wave|snap)|"
                  r"extreme cold|polar vortex|avalanche\w*|whiteout)\b"), None),
    ("wind", _r(r"\b(gales?|high winds?|wind (advisory|warning|watch)|damaging winds?|windstorms?|storm[- ]force|hurricane[- ]force wind|"
                r"derecho|storm (warning|watch)|gusts?)\b"), _SPORT),
    ("storm", _r(r"\b(thunderstorms?|lightning|hail\w*|severe (storm|weather)|squall\w*|storms?)\b"), _SPORT),
    ("heat", _r(r"\b(heat ?waves?|excessive heat|extreme heat|heat (advisory|warning|dome|index|stress)|record (high|heat|temperatures?)|"
                r"droughts?|scorching|dry spell)\b"), _SPORT),
    ("landslide", _r(r"\b(landslides?|mudslides?|mud ?flows?|rock ?falls?|rockslides?|debris flows?|slope collapse)\b"), _POLL),
    ("dustfog", _r(r"\b(dust storms?|dust|haboob|sandstorms?|fog\w*|smog|haze|air quality|smoke)\b"), None),
)
# Crime (wave 2, Dec 4 2026). Most specific first: a "shooting death" is a homicide, a "robbery shooting" a shooting.
CRIME = (
    ("homicide", _r(r"\b(murder\w*|homicid\w*|manslaughter|killed|killing|slain|slaying|stabbed to death|shot dead|shot and killed|"
                    r"beaten to death|body (was )?found|bodies found|remains found|human remains|found dead|death investigation)\b"), _SPORT),
    ("shooting", _r(r"\b(shoot\w*|shot|shots fired|gunfire|gunman|gunmen|gun ?shots?|opened fire|mass shooting|drive[- ]by|"
                    r"firearms?|rifle|handgun|armed (man|suspect))\b"), _SPORT),
    ("assault", _r(r"\b(assault\w*|stabb\w*|knife attack|attacked|beat(en|ing)|brawl\w*|punch\w*|rape[sd]?|sexual(ly)? abuse\w*|"
                   r"abuse[sd]?|domestic violence|carjack\w*|hate crime)\b"), _SPORT),
    ("robbery", _r(r"\b(robb\w*|burglar\w*|heist|break[- ]?ins?|broke into|smash[- ]and[- ]grab|looting|looted|theft|thie(f|ves)|stole|"
                   r"stolen|shoplift\w*|holdup|hold-up|ram[- ]raid)\b"), _SPORT),
    ("missing", _r(r"\b(missing|disappear\w*|vanish\w*|abduct\w*|kidnap\w*|amber alert|silver alert|search for|search (and|&) rescue|"
                   r"last seen|whereabouts)\b"), _SPORT),
    ("arson", _r(r"\b(arson\w*|set (on )?fire|set alight|firebomb\w*|fire[- ]?bomb\w*|molotov|torch(ed|ing)|petrol bomb|"
                 r"incendiar\w*|deliberately (lit|set))\b"), None),
    ("drugs", _r(r"\b(drugs?|narcotic\w*|cocaine|heroin|fentanyl|meth\w*|opioids?|cannabis|marijuana|cartel\w*|trafficking|"
                 r"smuggl\w*|overdos\w*|seiz\w*|bust)\b"), _SPORT),
    ("fraud", _r(r"\b(fraud\w*|scam\w*|embezzl\w*|bribe\w*|brib(ery|ing)|launder\w*|ponzi|ripoff|swindl\w*|forg(ed|ery)|"
                 r"counterfeit\w*|identity theft|phishing|kickbacks?|insider trading|corruption|extort\w*|tax evasion)\b"), None),
    ("pursuit", _r(r"\b(chase\w*|pursuit|manhunt|standoff|barricaded|fled|flee\w*|on the run|escaped|escapee|fugitive\w*|"
                   r"swat|hostage\w*|lockdown)\b"), _SPORT),
)

# Quake topic (wire_timeline cat_key "quake" also carries volcanoes). Default = seismic art; tsunami > volcano > damage.
QUAKE = (
    ("tsunami", _r(r"\b(tsunamis?|tidal waves?|seismic sea waves?)\b"), None),
    ("volcano", _r(r"\b(volcan\w*|eruptions?|erupt\w*|lava|magma|calderas?|ash (plume|cloud|fall)|pyroclastic)\b"), None),
    ("damage", _r(r"\b(collaps\w*|damag\w*|rubble|death toll|casualt\w*|trapped|rescu\w*|destroyed|"
                  r"killed|injur\w*)\b"), None),
)

# UAP topic. Anything that is a company / union / sport / entertainment headline that merely contains "UFO"/"alien" gets the neutral set.
_UAPNOISE = _r(r"\b(lufthansa|union|alien metals|stocks?|shares|nasdaq|earnings|investors?|fc|vs\.?|beat|game|movie|film|trailer|"
               r"album|season|series|episode|alien: earth|airlines?|airport|flights?)\b")
UAP = (
    ("flir", _r(r"\b(flir|thermal (image|video|cam|footage|still)|infrared|i\.?r\.? (footage|video|cam)|night[- ]vision|heat signature)\b"), _UAPNOISE),
    ("radar", _r(r"\b(radars?|radar (track|contact|blip|scope|return)|tracked on radar|norad|primary return)\b"), _UAPNOISE),
    ("ocean", _r(r"\b(usos?|unidentified submerged|underwater (craft|object|lights?|uap|ufo)|submerged (craft|object|uap)|under( the)? sea)\b"), _UAPNOISE),
    ("disclosure", _r(r"\b(hearings?|congress|pentagon|declassif\w*|whistleblow\w*|testimon\w*|aaro|senate|house committee|foia)\b"), _UAPNOISE),
    ("orb", _r(r"\b(orbs?|spheres?|spherical|fireballs?|balls? of light|glowing balls?)\b"), _UAPNOISE),
    ("craft", _r(r"\b(triang\w+|discs?|disks?|saucers?|cigar|tic[- ]?tac|crafts?|flying objects?|metallic|hover\w*|pyramid)\b"), _UAPNOISE),
    ("lights", _r(r"\b(lights?|formations?|flashing|streaks?|glow\w*|drones?|luminous|bright objects?)\b"), _UAPNOISE),
    ("desert", _r(r"\b(ranch\w*|deserts?|mesas?|sagebrush)\b"), _UAPNOISE),
    ("anomaly", _r(r"\b(anomal\w*|lenticular|sky (anomaly|distortion)|hole in the (sky|cloud)|cloud (anomaly|disc|formation)|distortion)\b"), _UAPNOISE),
)


# Hazards that must never share one image. A headline naming two different families gets the neutral "general" set.
_FAMILY = {"wildfire": "fire", "flood": "water", "tropical": "water", "winter": "cold", "heat": "hot"}

RULES = {"weather": WEATHER, "crime": CRIME, "quake": QUAKE, "uap": UAP}
GENERIC = {"weather": "general", "crime": "general", "quake": "quake", "uap": "general"}

_LOCK = threading.Lock()
_FILES: dict = {}


def enabled() -> bool:
    return os.environ.get("BN_OG_SUB", "1").strip().lower() not in ("0", "false", "no", "off")


def _clean(title) -> str:
    s = re.sub(r"\s*[|]\s*BLACKOUT[.]NETWORK\s*$", "", str(title or ""), flags=re.I)
    return s.strip()


def classify(topic: str | None, title: str | None) -> str | None:
    """Subcategory slug for a story, or None when the topic has no subcategory art. Pure, no I/O."""
    rules = RULES.get((topic or "").lower())
    if not rules:
        return None
    t = _clean(title)
    hits = [sub for sub, req, forbid in rules if req.search(t) and not (forbid is not None and forbid.search(t))]
    fams = {_FAMILY[s] for s in hits if s in _FAMILY}
    if len(fams) > 1:
        return GENERIC.get(topic)
    return hits[0] if hits else GENERIC.get(topic)


def files(topic: str, sub: str) -> list:
    key = (topic, sub)
    with _LOCK:
        if key in _FILES:
            return _FILES[key]
    d = ASSETS / topic / sub
    fs = sorted(str(p) for p in d.glob("[0-9][0-9].jpg.b64") if p.is_file()) if (_SLUG.match(topic or "") and _SLUG.match(sub or "") and d.is_dir()) else []
    with _LOCK:
        _FILES[key] = fs
    return fs


def variant(story_id, topic: str, sub: str) -> int:
    n = len(files(topic, sub))
    if n <= 0:
        return 0
    seed = f"{topic}:{sub}:{(story_id or '').strip().lower()}"
    return int(hashlib.sha1(seed.encode("utf-8")).hexdigest(), 16) % n + 1


def pick(story_id, topic: str | None, title: str | None):
    """(sub, variant 1..N) for a story, or None (caller keeps the legacy topic card)."""
    if not enabled() or not topic:
        return None
    sub = classify(topic, title)
    if not sub or not files(topic, sub):
        return None
    return sub, variant(story_id, topic, sub)


def image_url(topic: str, sub: str, v: int) -> str:
    return f"{SITE}{URL_PREFIX}{topic}/{sub}/{int(v):02d}.jpg?v={VERSION}"


_BYTES: dict = {}


def jpeg(topic: str, sub: str, v: int) -> bytes | None:
    fs = files(topic, sub)
    if not (1 <= int(v) <= len(fs)):
        return None
    k = (topic, sub, int(v))
    with _LOCK:
        hit = _BYTES.get(k)
    if hit is not None:
        return hit
    try:
        body = base64.b64decode(Path(fs[int(v) - 1]).read_bytes())
    except Exception:
        return None
    if body[:2] != b"\xff\xd8":
        return None
    with _LOCK:
        _BYTES[k] = body
    return body


def all_cards():
    """[(topic, sub, n)] for tests and the contact sheet."""
    out = []
    if ASSETS.is_dir():
        for td in sorted(p for p in ASSETS.iterdir() if p.is_dir()):
            for sd in sorted(p for p in td.iterdir() if p.is_dir()):
                out.append((td.name, sd.name, len(files(td.name, sd.name))))
    return out
