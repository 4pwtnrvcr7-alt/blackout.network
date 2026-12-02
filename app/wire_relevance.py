"""Wire relevance gate (Nov 30 2026; on the live site it is used only by the cloud wire hub, wire_hub.py, Matt: "only genuine threat and emergency news on the Wire").

The wire engine polls ~35,000 feeds, many of them general blogs, so the scanner's keyword scoring lets through items such as
"Why Productivity Hacks Fail ..." (scored cyber on the word "hacks"), game reviews and trailers. This gate decides, from the
headline, the category and the source hosts only, whether a stored row is threat/emergency news. It never deletes or rescores
anything: a row it rejects stays in the database and on its own story page; it is just not shown on the Wire.

offtopic(title, category, rank, hosts) -> reason string, or None when the row may be shown.
  1. Rank 7+ is never touched.
  2. Hard non-news shapes (reviews, trailers, obituaries, shopping guides, life/productivity hacks, courses, guidance pages,
     travel advice, partnership/product announcements without a threat word) are off-topic.
  3. Explainer headlines (start with Why / How) are off-topic unless an official agency feed reports them.
  4. Rows reported only by non-agency sources need a concrete threat or emergency word in the headline (English plus common
     Spanish, French, German, Portuguese, Italian and Danish terms). Agency feeds (NWS, USGS, FEMA, NHC, WHO, CISA/NVD, ...) pass.
Kill switch: BN_WIRE_RELEVANCE=0.
"""
import os, re

def on():
    return os.environ.get("BN_WIRE_RELEVANCE", "1") != "0"

OFFICIAL = re.compile(r"(^|\.)(weather\.gov|usgs\.gov|fema\.gov|noaa\.gov|who\.int|nist\.gov|cisa\.gov|gdacs\.org|cyber\.gc\.ca|geonet\.org\.nz|"
                      r"seismicportal\.eu|gfz\.de|gfz-potsdam\.de|sismologia\.cl|check-for-flooding\.service\.gov\.uk|meteo\.dz|ecdc\.europa\.eu|"
                      r"emsc-csem\.org|jma\.go\.jp|ncsc\.gov\.uk|cert\.europa\.eu|ready\.gov|nhc\.noaa\.gov|tsunami\.gov|volcano\.si\.edu|"
                      r"metoffice\.gov\.uk|bom\.gov\.au|dwd\.de|meteoalarm\.org|reliefweb\.int|wikipedia\.org|gunviolencearchive\.org|"
                      r"msrc\.microsoft\.com|"
                      # Dec 2 2026 (CD-27): official executive, cabinet, legislature, filings, and foreign leader hosts
                      r"whitehouse\.gov|state\.gov|defense\.gov|treasury\.gov|justice\.gov|dhs\.gov|va\.gov|ustr\.gov|"
                      r"federalregister\.gov|congress\.gov|senate\.gov|house\.gov|speaker\.gov|supremecourt\.gov|sec\.gov|"
                      r"af\.mil|marines\.mil|spaceforce\.mil|navy\.mil|army\.mil|odni\.gov|"
                      r"pm\.gc\.ca|pm\.gov\.au|gov\.uk|governo\.it|gov\.br|thepresidency\.gov\.za|gov\.za|"
                      r"president\.go\.ke|beehive\.govt\.nz|setkab\.go\.id|un\.org|europa\.eu|ecb\.europa\.eu)$", re.I)

# Official government / leader actions that belong on the Wire even when they are not a disaster or crime.
GOV_ACTION = re.compile(
    r"executive order|presidential (?:memorandum|action|proclamation|directive)|white house|"
    r"prime minister|secretary of (?:state|defense|defence|the treasury|homeland)|attorney general|"
    r"first lady|cabinet (?:secretary|minister|meeting|reshuffle)|state department|"
    r"pentagon briefing|nato (?:summit|secretary general)|signed into law|federal register|"
    r"house speaker|majority leader|press briefing|official statement|sanction", re.I)

HARD = re.compile(
    r"\b(review|recensione|reseña|critique|trailer|teaser|gameplay|obituary|obituaries|podcast|episode|webinar|course|curriculum|"
    r"productivity|life ?hacks?|money ?hacks?|growth ?hacks?|cooking|recipe|horoscope|"
    r"cyber monday|cyber week|black friday|singles day|hackathon|deals?|shopping|gift guide|things you should(n'?t| not)? buy|"
    r"guidance:|transparency data|travel advice|marketing authori[sz]ations?|territory identifiers|"
    r"trees for troops|holiday cheer|sanctions? (phase|expansion|project)|lng (terminal|train)|train \d+|mt/y|final investment decision|validation event|training packages?|"
    r"documentary|box office|celebrity|red carpet|fashion|wedding|"
    r"how we protected|unlocking space for investment|cyber resilience|best practices|lessons learned|in the era of|"
    r"sponsored|press kit|market report|market size|cagr|"
    r"casinos?|online slots|slot games?|sportsbook|betting tips|bonus codes?|free spins|shocking truth|fili[eè]re d'avenir)(?!\w)", re.I)

CYBER = re.compile(
    r"(cyber|\bhack(ed|ers?|ing|eo|ea|eando|eado|eri|erii)?\b|ransomware|malware|phishing|vulnerab|cve-|exploit|zero-day|0-day|ddos|"
    r"data breach|data leak|breach(ed|es)?\b(\W+\w+){0,4}\W+(account|data|system|network|server|record|database|platform|customer|user|site|email)|"
    r"\bbreached\b|hit by (a |cyber )?breach|breach\W*$|dark web|outage|botnet|spyware|trojan|backdoor|encryption|password|credential|security (flaw|update|advisory|patch|incident|bug)|"
    r"advisory|sicherheitslücke|stolen data|data theft|leaked data|infostealer|wiper|apt\d+|threat actor|scam|fraud)", re.I)

# Nov 30 2026 (Matt): features, personal-angle pieces, daily roundups and labour disputes are not threat news.
FEATURE = re.compile(
    r"(^\s*(?:underbelly of|inside the|the rise of|the future of|the hidden|a look at|explainer:|analysis:|opinion:|comment:|column:|editorial:|podcast:|watch:|listen:)|"
    r"\bcould be a (?:paradise|haven|goldmine)\b|\breveals? (?:she|he|they)(?:'|\u2019)?(?:s| is| are| was)\b|\b(?:she|he)(?:'|\u2019)s prepping\b|\bprepping for\b|"
    r"[:\-\u2013\u2014]\s*analysis\s*$|\bwikipedia current events\b|\bcurrent events for (?:january|february|march|april|may|june|july|august|september|october|november|december)\b)", re.I)
LABOUR = re.compile(
    r"(\b(?:threatens?|threaten|plans?|calls?|announces?|begins?|starts?|go(?:es)? on|vote for|votes? to|declares?) (?:a |an |indefinite |nationwide |national |general |\d+-day )*(?:strike|walkout|industrial action)\b|"
    r"\bstrike over (?:pay|wages?|salar\w+|allowances?|unpaid|unimplemented|agreements?|conditions)\b)", re.I)

EXPLAINER = re.compile(r"^\s*(why|how|is your|are you|should you|can you|what you need)\b", re.I)

THREAT = re.compile(
    r"(attack|airstrike|air strike|strikes?\b|missile|rocket|drone|bomb|explosi|blast|shoot|shot\b|gunman|gunmen|gunfire|killed|kills?\b|"
    r"dead\b|deaths?\b|death toll|died|\bdies\b|injur|wounded|hostage|kidnap|abduct|\bwar\b|invasion|invade|\btroop|\btarget(ed|ing|s)?\b|houthi|hezbollah|hamas|military|ceasefire|"
    r"clash|riot|protest|unrest|martial law|coup|terror|insurgen|militant|arrest|charged|sentenc|convicted|murder|stabb|assault|"
    r"fire\b|fires\b|wildfire|blaze|flood|storm|hurricane|typhoon|cyclone|tornado|earthquake|quake|tsunami|erupt|volcan|landslide|"
    r"avalanche|drought|heat ?wave|cold snap|blizzard|freez|evacuat|emergency|warning|watch\b|advisory|alert|outbreak|virus|disease|"
    r"infect|epidemic|pandemic|ebola|marburg|cholera|measles|mpox|flu\b|h5n1|recall|contaminat|poison|toxic|leak|spill|crash|collision|"
    r"derail|capsiz|sank|\bsink|accident|collapse|outage|blackout|power cut|cyber|\bhack(ed|ers?|ing|eo|ea|eando|eado|eri|erii)?\b|breach|convict|ransomware|malware|phishing|"
    r"vulnerab|cve-|exploit|zero-day|ddos|data theft|stolen data|sanction|nuclear|radiation|radioactive|chemical|biolog|threat|danger|"
    r"crisis|shortage|famine|bank failure|bank run|default|bankrupt|missing|rescue|solar flare|geomagnetic|\bcme\b|asteroid|\bufo|\buap|"
    r"security|safety|genocide|refugee|displaced|siege|shelling|artillery|massacre|execution|\bspy|espionage|smuggl|trafficking|cartel|"
    r"fraud|scam|extort|lockdown|curfew|disaster|catastroph|fatal|casualt|victim|"
    r"hate crime|antisemit|islamophob|racially motivated|swastika|vandali[sz]|neo-nazi|white supremac|extremis|loot|tear gas|"
    r"\b(falls?|fell|drops?|dropped|plunges?|slumps?|surges?|soars?|tumbles?|jumps?)\b.*\b(prices?|sales|stocks?|shares|markets?|oil|gold|bitcoin|crypto|rates?|inflation|gdp|jobs|unemployment)\b|"
    r"\b(prices?|sales|stocks?|shares|markets?|oil|gold|bitcoin|crypto|rates?|inflation|gdp|unemployment)\b.*\b(falls?|fell|drops?|plunges?|slumps?|surges?|soars?|tumbles?|jumps?)\b|"
    r"recession|inflation|rate hike|rate cut|"
    r"\b(iran|israel|gaza|west bank|ukraine|russia|kremlin|north korea|pyongyang|taiwan|syria|yemen|sudan|lebanon|hezbollah|houthis?|"
    r"nato|pentagon|beijing|south china sea|kashmir|sahel|white house|executive order|prime minister|first lady|secretary of state)\b|"
    # es / pt / it
    r"ataque|atentado|terremoto|sismo|tsunami|muert|morto|mort[io]\b|herid|ferit|explos|incendi|inundac|inonda|huracán|furacão|tormenta|tempesta|"
    r"alerta|allerta|guerra|prisi[oó]n|pris[aã]o|detenid|arrestat|secuestr|tiroteo|desastre|"
    # fr
    r"attaque|séisme|seisme|tué|blessé|incendie|inondation|tempête|guerre|prison|condamn|otage|"
    # de / da
    r"angriff|erdbeben|tote|verletzt|überschwemm|hochwasser|sturm|warnung|sicherheitslücke|krieg|festgenommen|"
    r"angreb|cyberangreb|dræbt|oversvømmelse|"
    # Dec 2 2026 (CD-30, Matt pt239u "crime is everywhere ... this thing should be humming"): crime words that were missing, so
    # police newsroom / crime desk headlines such as "Homicide at 400 N Ervay Street", "Cold case appeal over 1978 killing",
    # "UK man jailed for online blackmail" or "Robbery suspect arrested" no longer fail the threat-word rule.
    r"homicid|manslaughter|killing|\bslain\b|\bslay|robber|robbed|carjack|burglar|break-in|\btheft|thie(f|ves)|\bstole|stolen|shoplift|"
    r"\brape[ds]?\b|sexual(ly)? (assault|abus)|molest|child (abuse|exploitation|sex)|grooming|\babuse|indict|guilty|\bjail|prison|inmate|"
    r"suspect|fugitive|manhunt|escaped|standoff|pursuit|police chase|officer-involved|\bguns?\b|handgun|firearm|knife|machete|weapon|"
    r"fentanyl|\bmeth\b|cocaine|heroin|drug (bust|raid|seizure|ring|deal)|\bseiz(ed|ure|es)\b|\braids?\b|overdose|arson|strangl|"
    r"domestic violence|blackmail|\bgangs?\b|wanted (man|woman|person|suspect|fugitive|for)|"
    # es / pt / fr / de / it / nl / sv crime desks (Mexico, LatAm, Europe)
    r"asesin|homicidio|homicídio|balacera|balead|ejecutad|feminicid|femminicid|narco|cártel|\brobo\b|roubo|asalt|assalto|enfrentamiento|"
    r"delincuen|fosa clandestina|desaparecid|violaci[oó]n|agresi[oó]n|apuñal|tiroteio|polic[ií]a|meurtre|fusillade|poignard|braquage|"
    r"agress|interpell|garde à vue|règlement de comptes|\bmord|totschlag|erstochen|erschossen|schüsse|messerangriff|\braub|überfall|"
    r"einbruch|festnahme|tatverdächtig|vergewaltig|brandstift|omicidio|uccis|accoltell|sparator|rapina|carabinieri|moord|doodgeschoten|"
    r"steekpartij|schietpartij|overval|aangehouden|skjuten|skottlossning|knivhugg|\brån\b|gripen|sprängning)", re.I)

# Dec 2 2026 (Matt t287u): UFO / UAP beat. Strong UFO-specific terms only ("alien" alone is immigration, "UAP" alone can be the
# United Australia Party). Used by the cloud hub to gate mixed (general science / news) UFO tag feeds and to label general-news UFO stories.
UAP_RX = re.compile(
    r"(\bufos?\b|\bufology\b|\bufologist\w*|\buaps?\b(?!.{0,40}\b(?:party|palmer|election|candidate|senate|seat)\b)|\bovnis?\b|\bnlo\b|\bufo\b|"
    r"unidentified (?:flying|aerial|anomalous)|anomalous (?:aerial|phenomen\w*)|flying saucers?|flying disc|extraterrestrial\w*|extraterrestre|"
    r"\baaro\b|\balien (?:craft|ship|spacecraft|abduction|life|visitors?|encounter|contact|sighting|technology|bod(?:y|ies))|\baliens?\b.{0,30}\b(?:sighting|spotted|visit|craft|UFO)|"
    r"\bnon-?human (?:intelligence|craft|origin)|\bnhi\b|tic[- ]tac|skinwalker|roswell|area 51|crop circles?|\bufo\b|"
    r"\u30e6\u30fc\u30a8\u30d5\u30aa\u30fc|\u672a\u78ba\u8a8d\u98db\u884c|\u98db\u789f|\u98de\u78df|\ube44\ud589\uccb4|\u041d\u041b\u041e)", re.I)

def offtopic(title, category="", rank=0, hosts=()):
    if not on():
        return None
    t = " ".join(str(title or "").split())
    if not t:
        return None
    try:
        rank = int(rank or 0)
    except Exception:
        rank = 0
    if rank >= 7:
        return None
    hosts = [h.lower() for h in (hosts or ()) if h]
    official = any(OFFICIAL.search(h) for h in hosts)
    if HARD.search(t) and not (official and THREAT.search(t)):
        return "not threat news"
    if EXPLAINER.search(t) and not official:
        return "explainer"
    if FEATURE.search(t):
        return "feature or roundup"
    m = LABOUR.search(t)
    if m and not THREAT.search(t[:m.start()] + " " + t[m.end():]):
        return "labour dispute"
    if str(category or "").lower().startswith("cyber") and not CYBER.search(t):
        return "not cyber news"
    if official:
        return None
    cat = str(category or "").lower()
    if cat == "ufo/uap":
        return None          # a dedicated beat: no threat word needed (mixed feeds are gated by UAP_RX in the hub)
    if cat in ("political", "politics", "people", "gov", "government", "figures") and GOV_ACTION.search(t):
        return None
    if not THREAT.search(t) and not GOV_ACTION.search(t):
        return "no threat in headline"
    return None

def archive_off(title):
    """Archive rows skip the threat-term rule (old agency items), but daily roundups and features still stay off the Wire."""
    if not on():
        return False
    return bool(FEATURE.search(" ".join(str(title or "").split())))

def hosts_of(links):
    """Source hosts from a row's links column (JSON list of {"url"} / {"u"} dicts or plain strings)."""
    import json
    from urllib.parse import urlparse
    try:
        L = json.loads(links) if isinstance(links, str) else (links or [])
    except Exception:
        return []
    out = []
    for l in L if isinstance(L, list) else []:
        if isinstance(l, dict):
            u = l.get("url") or l.get("u") or ""
        else:
            u = str(l or "")
        try:
            h = urlparse(u).netloc.lower()
        except Exception:
            h = ""
        if h:
            out.append(h)
    return out
