"""Strict publish gate and category-tag check for the regular wire path (CD-111, Dec 5 2026).

Matt's rule: off-topic stories and false category tags never reach /wire, the map or X, and are caught before publish.
Anything unsure does not publish. A story publishes only when its headline shows a concrete incident of the category it is
filed under (crime, conflict, weather, wreck, hazard, quake, cyber, disease, unrest, markets, infra, politics, people, deaths,
faith, space, uap, scandal) and nothing in the headline marks it as sport, entertainment, lifestyle, opinion, advice, policy,
ceremony, promotion or an aftermath feature.

verdict(title, summary="", key="", rank=0, sources=(), hosts=()) -> (ok, key, reason)
    ok False: do not publish (reason says why). ok True: key is the category the headline supports; it equals the stored
    key whenever the stored key is supported, so a correct tag is never changed. A wrong tag is replaced by the first
    supported category; when none is supported the story is dropped.
Exempt (always ok): official agency / structured feeds (weather.gov, USGS, EMSC, GDACS, FEMA, ...), because their items are
    events by construction. Rank 7+ skips the evidence test (the veto and tag checks still run).
Pure functions, no network, no database. Kill switch: BN_WIRE_STRICT=0.
"""
import os, re
from functools import lru_cache


def on():
    return os.environ.get("BN_WIRE_STRICT", "1") != "0"


# ---------------------------------------------------------------- exempt official / structured sources
_STRUCT_SRC = re.compile(
    r"weather\.gov|\bNWS\b|NOAA|seismicportal|USGS|GDACS|EMSC|GeoNet|GEOFON|GFZ|VAAC|SIGMET|MeteoAlarm|IODA|\bJMA\b|BMKG|INGV|AFAD|"
    r"\bCSN\b|\bSPC\b|EONET|FEMA|tsunami|\bCDC\b|RansomLook|volcan|Seattle Fire|SFPD|Dallas PD|police dispatch|DataSF|check-for-flooding|GovInfo|"
    r"NIFC|WFIGS|State Dept|Federal Reserve|Federal Register|\bCISA\b|\bKEV\b|\bNVD\b|\bWHO\b|ECDC|ReliefWeb|SWPC|space weather|Met Office|BOM\b|Bureau of Meteorology|"
    r"Environment Agency|Flood warnings|NHC|National Hurricane|FAA\b|NTSB|White House|State Department", re.I)
_OFFICIAL_HOST = re.compile(
    r"(^|\.)(weather\.gov|usgs\.gov|fema\.gov|noaa\.gov|who\.int|nist\.gov|cisa\.gov|gdacs\.org|cyber\.gc\.ca|geonet\.org\.nz|seismicportal\.eu|"
    r"gfz\.de|gfz-potsdam\.de|sismologia\.cl|check-for-flooding\.service\.gov\.uk|meteo\.dz|ecdc\.europa\.eu|emsc-csem\.org|jma\.go\.jp|"
    r"ncsc\.gov\.uk|cert\.europa\.eu|ready\.gov|nhc\.noaa\.gov|tsunami\.gov|volcano\.si\.edu|metoffice\.gov\.uk|bom\.gov\.au|dwd\.de|"
    r"meteoalarm\.org|reliefweb\.int|gunviolencearchive\.org|msrc\.microsoft\.com|nasa\.gov|seattle\.gov|faa\.gov|ntsb\.gov|"
    r"ioda\.inetintel\.cc\.gatech\.edu|inetintel\.cc\.gatech\.edu|ransomlook\.io|afad\.gov\.tr|ingv\.it|bmkg\.go\.id|csn\.uchile\.cl)$", re.I)
# Dec 5 2026 (CD-111 v2): government PRESS-RELEASE hosts (whitehouse.gov, gov.uk, army.mil, dvidshub.net, va.gov, europa.eu, un.org, gov.za, ...) and
# news outlets (cidrap.umn.edu) are not event feeds: "New medal to recognise magistrates" or "Quick takes" must pass the same gate as any outlet.
_OPINION_SRC = re.compile(r"\bopinion\s*[|:/\-–—]|\b(?:editorial|letters?|commentary|columns?|columnists?|blog|podcast|horoscope|dear abby|gossip)\b", re.I)


# ---------------------------------------------------------------- neutralize collisions (names / figures of speech that contain a threat word)
_NEUTRAL = re.compile(
    r"\b(?:tax|trade|budget|policy|partisan|cultural|legal|regulatory)\s+clashes\b|\bclashes?\s+(?:with|over)\s+(?:paris|brussels|washington|berlin|london|beijing|the (?:eu|government|party|union))\b|\bstab in the back\b|"
    r"\bwhat\s+killed\s+(?:her|his|their|my|the)\b.{0,30}\b(?:career|campaign|bid|hopes|chances|deal|bill|momentum)\b|\band\s+a\s+storm\b|"
    r"\bstorm\s+(?:drains?|water|sewers?|chaser|chasers|shelters?)\b|\bflood\s+of\s+(?:AI|new|bad|complaints|calls|emails|messages|applications|content|memes|cash|money|requests|tributes|support|orders|interest)\w*|"
    r"\b(?:fire|brain|twitter|social[- ]media|media|political|perfect)\s*storm\b|\bstorm\s+(?:of|over|in a)\b|\bstorm\s+clouds\b|"
    r"\b(?:political|electoral|cultural|economic|financial|social|ratings)\s+(?:earthquake|bomb|bombshell|tsunami|firestorm|meltdown|explosion|war|battle|blackout)\b|"
    r"\b(?:price|trade|culture|solar|tax|turf|bidding|custody|legal|land|proxy|streaming)\s+wars?\b|\bwar\s+(?:of words|on (?:waste|poverty|drugs?))\b|"
    r"\binjured\s+reserve\b|\b(?:\d+|one|two|three|four|five|six)-shot\b|\bshots?\s+(?:back|behind|ahead|clear|off)\b|\bshot\s+(?:clock|put)\b|\bbreakfast\s+hack\b|\b(?:life|money|food|kitchen|travel|home|cleaning|beauty|growth|productivity|hair|fitness)\s*hacks?\b|\bhacks?\s+(?:for|to)\b|"
    r"\bcyber\s+(?:monday|week|smart|savvy|safe|aware\w*|resilien\w+|hygiene|workforce|skills|careers?|talent|champions?|ambassadors?)\b|"
    r"\bdeath\s+(?:sentences?|penalty|row|valley|stranding)\b|\bnear[- ]death\b|\bfire\s+(?:sale|drill|alarm test)\b|\bfire\s*(?:works|side)\b|"
    r"\bfire\s+up\b|\bunder\s+fire\b|\bblow(?:s|n)?\s+(?:up|away)\b|\bkilling\s+(?:it|time)\b|\bkill\s+(?:the|a|this)\s+(?:mood|vibe|buzz)\b|\bbomb\s+cyclone\b|\b(?:army|sea|air) cadets?\b|\bsalvation army\b|\bbaseball\s+bat\b|\bcricket\s+bat\b|\bgolf\s+carts?\b|\bfootball\s+(?:fields?|pitch(?:es)?|stadiums?)\b|\bheart attack\b|\bpanic attack\b|\bcardiac arrest\b|\bturns?\s+fire\s+on\b|\bfires?\s+back\b|\bopens?\s+fire\s+on\s+(?:critics|rivals)\b",
    re.I)


def neutralize(t):
    try:
        import wire_qa_gate as _QG
        t = _QG.neutralize(t)
    except Exception:
        pass
    return _NEUTRAL.sub(" ", t)


# ---------------------------------------------------------------- vetoes (a headline that carries one of these is not threat news)
_FORMAT = re.compile(
    r"\?\s*$|\?\s+\S|\blet[\u2019']s\b|\bwe (?:need|must|should)\b|^\s*(?:why|how|what|who|when|where|which|should|could|can|is|are|do|does|did|will|would)\b[^.!]{0,140}$|"
    r"^\s*(?:i|i'm|i've|i'd|my|we|we've|our|me)\b|\b(?:i|my|me|we|our|us)\s+(?:told|asked|think|thought|was|am|have|had|did|won't|can't|didn't|wish|love|hate|learned|found|tried|survived|almost)\b|"
    r"^\s*(?:letters?|opinion|editorial|commentary|analysis|explainer|column|dear abby|ask amy|ask the|insight|perspective|review|recap|live updates?)\s*[:|\-–—]|"
    r"^\s*(?-i:(?!(?:[A-Z]+ )*(?:ALERT|NEWS|UPDATE|UPDATES|BREAKING|WATCH|WARNING|ADVISORY|TRAFFIC|WEATHER|CRIME|LIVE|EXCLUSIVE|DEVELOPING|URGENT|HAPPENING|REPLAY|VIDEO)\b)(?:[A-Z][A-Z.'’\-]{2,} [A-Z][A-Z.'’\-]{2,}(?: [A-Z][A-Z.'’\-]{2,}){0,2}|[A-Z][A-Z.'’\-]{6,}):\s)|\s[—–-]\s*(?-i:[A-Z][A-Z .'’\-]{5,}$)|"
    r"\bdear abby\b|\bask amy\b|\bwhat to (?:know|expect|watch)\b|\bhere(?:'s| is| are) (?:what|why|how|the)\b|\beverything you need to know\b|\bexplained\b|"
    r"\b(?:opinion|analysis|editorial|commentary|op-ed|essay|column|podcast|newsletter|interview|talk|q&a|in pictures|photos?|photo gallery|video|watch|listen|livestream|live blog)\s*[:|]|"
    r"!\s*$|\b(?:you won't believe|shocking|heartbreaking|heartbroken|hilarious|adorable|viral|goes viral|trending)\b|"
    r"^\s*(?:top|best|worst)\s+\d+\b|^\s*(?:these|this|here|meet|inside|look|a look|all sides|the (?:real|hidden|untold))\b|\b(?:ten|\d+)\s+(?:questions|reasons|lessons|facts)\b|\b(?:is|are) becoming\b|\brecord number of\b|\bfigures show\b|\bstatistics\b|\b\d+\s+(?:things|ways|reasons|tips|signs|best)\b|\bhow to\b|\bwhat it means\b|\bthe (?:truth|prophecy|secret|story|case|shame|legacy|rise|fall|mystery) (?:of|behind|about)\b|"
    r"\barchive\b|\b(?:sunny solution|word of the year|a look back|looking back|year in review|through the years|remembered|remembers|reflects?|reflection|prophecy|legendary|iconic|rocked by|only two left|close calls?|almost died|private diary|diary revealed)\b", re.I)

_ENT = re.compile(
    r"\b(?:nfl|nba|mlb|nhl|mls|wnba|ncaa|ufc|wwe|aew|f1|formula ?1|grand prix|premier league|champions league|europa league|la liga|serie a|bundesliga|"
    r"fifa|uefa|world cup|olympics?|olympic|paralympic|super bowl|world series|stanley cup|playoffs?|postseason|preseason|offseason|"
    r"football|soccer|cricket|rugby|tennis|golf|swimming|boxing|boxer|wrestling|wrestler|athletics|marathon|baseball|basketball|hockey|volleyball|"
    r"quarterback|receiver|linebacker|goalkeeper|striker|midfielder|batsman|wickets?|innings|touchdown|"
    r"fixture|kick-?off|line-?up|roster|draft pick|transfer window|tournament|championships?|trophy|world records?|\d+-\d+\s+(?:win|victory|defeat|loss|draw)|"
    r"movie|film|films|cinema|box office|trailer|premiere|album|singer|rapper|actor|actress|celebrity|celebrities|hollywood|bollywood|netflix|"
    r"disney|oscars?|grammys?|emmys?|bafta|red carpet|reality (?:tv|show)|tv show|tv series|series finale|streaming|concert|"
    r"gaming|gamer|esports|playstation|xbox|nintendo|anime|"
    r"recipe|recipes|diet|weight loss|horoscope|travel tips|holiday shopping|gift guide|black friday|"
    r"christmas (?:tree lighting|market|lights|parade)|lottery|powerball|jackpot|skincare|fashion week)\b", re.I)
_SPORT_CTX = re.compile(r"\b(?:injured reserve|playoffs?|waivers?|roster|draft pick|quarterback|receiver|linebacker|running back|nfl|nba|mlb|nhl|mls|premier league|la liga|bundesliga|serie a|records? (?:set|broken)|free-?kick|dominant|goals?|golfers?|swimmers?|relay|medal\w*|finals?|semi-?finals?|qualif(?:y|ies|ied)|scores?|scored|beat|beats|defeats?|defeated|victory|advances|hat-?trick|pitcher|rebounds?|touchdowns?|\d-shot|shots? back|retains? (?:the )?lead|round \d|leaderboard|pga|lpga|birdies?|bogeys?|singles|second-half|first-half|super bowl|set point|innings|overtime)\b", re.I)
_STRONG_HARM = re.compile(r"\b(?:killed|kills|dead|dies|died|death|injur\w+|arrest\w*|shot|stabb\w*|murder\w*|crash\w*|collaps\w+|explosions?|hospitali[sz]ed|fatal\w*|victims?|missing|evacuat\w+)\b", re.I)
# a real crime / violence / disaster verb rescues an entertainment or sport word ("fans arrested after riot", "singer shot dead")
_VIOLENT_RESCUE = re.compile(
    r"\b(?:arrested|charged|indicted|shot|stabbed|murdered|slain|shot dead|killed|attack(?:ed|s)?|riot(?:s|ers)?|clash(?:es|ed)?|bomb\w*|explosion|"
    r"hostage\w*|kidnap\w*|abduct\w*|crash(?:ed|es)?|fire|blaze|collaps\w+|evacuat\w+|hospitali[sz]ed|stampede|assault\w*|rape\w*|threat\w*|"
    r"police|gunman|gunmen|gunfire|tear gas|injured|wounded|hurt)\b", re.I)
_SOFT = re.compile(
    r"\b(?:rebuild\w*|reopen\w*|clean-?up|plans?\b|planned|proposal|proposes?|unveils?|inaugurat\w+|ribbon|ceremony|"
    r"memorial (?:lecture|service|fund|concert)|lecture|stakeholders?|council tasks|tasks stakeholders|calls? (?:on|for)|urges?|urged|"
    r"partner(?:s|ship)? with|joins? forces|signs? (?:mou|agreement|deal)|memorandum|collaborat\w+|initiative|programme|program|"
    r"jobs|tourism|opportunit\w+|investments?|invests?|funding|grants?|budget|tax(?:es)?|bill\b|legislation|regulation|policy|policies|ruling|"
    r"apprenticeships?|scholarships?|awards?|honou?rs?|celebrat\w+|anniversary|years? (?:after|since|ago)|vigil|tribute|things to know|remembered|remembers|beloved|fundrais\w+|donat\w+|charity|"
    r"summit|conference|forum|workshop|seminar|webinar|training|drill|exercise|simulation|campaign|awareness|survey|poll|study|studies|research|report says|"
    r"warns? of|warning of|fears? of|could|may|might|plans to|aims? to|seeks? to|bids? to|looks? to|hopes? to|"
    r"stockpil\w+|prepar\w+|readiness|resilien\w+|capacity|strengthen\w*|boost\w*|improv\w+|promote\w*|empower\w*|reform\w*|"
    r"reduced?|relief for|property tax|compensation|insurance|insurer|liabilit\w+|scooter owner|policy voids|fake insurance|"
    r"hold flood drill|flood control bill|rivalry|spills onto|podium|governor rivalry|gofundme|mourns|fire safety|safety (?:education|week|tips|campaign)|education|will (?:guard|deploy|patrol)|advocates?|advocacy|supreme court|weapons bans?|assault weapons bans?|(?:court|judge) (?:accepts|adjourns|defers|reserves|seems|hears|weighs)|jail report|tracking mechanism|clean energy|energy transition|financial strain|legacy|hangs over|(?:eu|new|parts|trade|trading|tax|safety|licensing) rules|expects?|expected to|likely to|portends?|outlook|chart pattern|poised to|warn(?:s|ed|ing)? (?:about|against)|caution|disburse\w*|memory|memories|pearl harbor|world war|wwii|ww2|ww3|d-day|new jail|counter terror)\b", re.I)
_SOFT_OVERRIDE = re.compile(r"\b(?:sentenced (?:to|for)|convicted of|jailed (?:for|\d+)|pleaded (?:guilty|no)|indicted (?:on|for)|executed|smuggl\w+|(?:red|orange) alert|overflow\w*|mauled|to death|riots?|rioters?|protesters?|clash\w*|tear gas|killed|kills|dead|dies|died|death toll|fatal\w*|injur\w+|wounded|shot|stabb\w*|murder\w*|arrest\w*|charged|crash\w*|explosions?|blasts?|hostages?|kidnap\w*|abduct\w*|evacuat\w+|missing|trapped|rescued|bushfires?|wildfires?|blizzard|hurricane|typhoon|cyclone|tornado|earthquake|ransomware|breach\w*|outbreak|cyber-?attacks?|hacked?|offline|exploit\w*|vulnerab\w+|flaws?|attacked|shelling|bombed|bombing|gunm[ae]n|massacre|casualt\w+|shootings?|stabbed|explosives?|arson\w*)\b", re.I)
# aftermath / soft words that do NOT block when an incident verb is also present (checked separately in _incident_ok)

# ---------------------------------------------------------------- per-category evidence (headline only; every test is on the neutralized title)
_NUM = r"(?:\d[\d,\.]*|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozens?|scores|hundreds?|thousands?|several|multiple|at least|more than|nearly|about|another)"
_HARM = re.compile(
    r"\b(?:kill(?:s|ed|ing|ings)?|dead|deadly|dies|died|death toll|deaths?\b|fatal(?:ly|ities)?|bloodbath|horror|injur\w+|wound(?:s|ed)|hurt|hospitali[sz]ed|critically|missing|trapped|drown\w*|"
    r"stabb\w*|stabs|shot|shoots?|shooting|gunm[ae]n|gunfire|murder\w*|slain|massacre|beaten|beats? .{0,25} to death|rap(?:e|ed|ist)|abduct\w*|kidnap\w*|hostages?|"
    r"burn(?:s|ed|t) to death|bod(?:y|ies) (?:found|recovered|pulled)|found dead|victims?|casualt\w+|survivors?|rescued|rescues?|stranded|evacuat\w+|displaced|swept away|"
    r"homeless|without power|power outages?|blackouts?|collaps\w+|destroy\w*|devastat\w+|damage\w*|toppl\w+|knock(?:s|ed) down|ripp\w+|batter\w*|hammer\w*|lash\w*|slam\w*)\b", re.I)
_QUAKE = re.compile(r"\b(?:earthquakes?|quakes?|tremors?|aftershocks?|tsunamis?|volcan\w+|eruptions?(?! of (?:violence|anger|joy|laughter|applause|protests?))|(?:volcano|lava|ash|crater|mount|mt)\b.{0,40}\berupt\w*|\berupt\w*.{0,40}\b(?:volcano|lava|ash|crater)|ash cloud|magnitude \d)\b", re.I)
_WX_CORE = re.compile(
    r"\b(?:tornado(?:es)?|twisters?|hurricane|typhoon|cyclone|tropical (?:storm|depression)|storms?|thunderstorms?|flood(?:s|ed|ing)?|floodwaters?|flash floods?|blizzard|snow(?:fall|storm)?|"
    r"ice storm|icy|wildfires?|bushfires?|brush fires?|forest fires?|heat ?wave|extreme heat|cold snap|freezing|avalanche|landslides?|mudslides?|torrential|"
    r"heavy rain\w*|monsoon|drought|gales?|high winds?|strong winds?|storm surge|hail|lightning|overflow\w*|red alert|red threshold|river flow|dust storm|sandstorm|smoke|wind chill|rain|veld ?fires?|grass ?fires?|(?:house|home|apartment|building|warehouse|commercial|structure|mulch|brush|grass|vegetation|vehicle|car|truck|moped|forest|barn|factory|church|school|hotel|restaurant|store|mall|garage|shed|bus|boat|tent|market|flat|godown|cliff[- ]?top|vegetation) fires?|fires? (?:crews?|department|service|brigade|broke|breaks|destroy\w*|damage\w*|gut\w*|rip\w*|sweep\w*|spread\w*|forc\w+|erupt\w*|at (?:a|an|the) (?:school|home|house|apartment|building|warehouse|factory|store|mall|church|mosque|temple|hotel|restaurant|market|plant|complex))|firefighters?|blaze|fire (?:in|at|near) [A-Z])\b", re.I)
_WX_SEVERE = re.compile(r"\b(?:tornado(?:es)?|twisters?|hurricane|typhoon|cyclone|blizzard|flash floods?|floodwaters?|flood(?:ed|ing|s)? (?:warning|watch|alert|risk|concern|damage|threat)|wildfires?|bushfires?|brush fires?|heat ?wave|heatwave|damaging winds?|hail|storm surge|ice storm|freezing rain|icing|winter storm|snow ?storm|river flooding|evacuees|landslides?|mudslides?|avalanche|dust storm|sandstorm|severe (?:weather|storms?|thunderstorms?)|weather (?:advisory|alert)|swelters?|engulfs?|torrential|overflow\w*|red alert|red threshold)\b", re.I)
_WX_IMPACT = re.compile(
    r"\b(?:flood(?:ed|ing|s)?|fatalities|deaths?|warning|watch|advisory|alert|emergency|damage\w*|destroy\w*|batter\w*|hammer\w*|lash\w*|hits?|hitting|struck|strikes?|threaten\w*|closed|closures?|cancel\w+|outages?|"
    r"power|evacuat\w+|rescue\w*|displac\w+|stranded|swept|touchdown|confirmed|intensif\w+|disrupt\w+|devastat\w+|killed|kills|dead|dies|died|injur\w+|missing|"
    r"trapped|drown\w*|collaps\w+|knock\w*|topple\w*|crop losses|losses|death|deaths|casualt\w+|shelters?|evacuees|surge|spreads?|burns?|burning|rages?|raging|"
    r"slam\w*|swamp\w*|inundat\w*|submerg\w*|overflow\w*|red alert|state of emergency|disaster)\b", re.I)
_FORECAST = re.compile(r"\b(?:forecasts?|chance of|quiet weather|drying out|what to expect|first alert|weather (?:update|outlook|tonight|today)|sunny|warm weekend|warm(?:s|ing)? up|cool(?:s|ing)? down|outlook|soggy|mild|temps?)\b", re.I)
_WRECK_CORE = re.compile(
    r"\b(?:accidents?|construction site|workplace|crane|scaffold\w*|drill rod|crash(?:es|ed)?|collisions?|collided|derail\w*|capsiz\w+|sank|sinks|sinking|ran aground|plane|aircraft|helicopter|jet|train|bus|ferry|boat|ship|vessel|"
    r"truck|lorry|trucks|suv|van|minibus|tractor|rickshaw|highway|expressway|crushed|car|vehicle|driver|motorcycle|motorist|cyclist|pedestrian|scooter|collaps\w+|explosions?|blasts?|gas leak|chemical|spill|blaze|tunnel|bridge|dam\b|mine|"
    r"building|factory|plant|refinery|pipeline|ran over|run over|struck by|hit by|hit-and-run|plunge\w*|overturn\w*|burst|blown up)\b", re.I)
_CRIME_STRONG = re.compile(
    r"\b(?:ends? in blood|(?:was|were|been) executed|(?:US|U\.S\.|state) executed|carries? out (?:the )?(?:lawful )?sentence|escape\w* (?:from )?(?:prison|jail)|search for (?:the )?(?:ex-|escaped|fugitive)\w*|arrest\w*|charged|charges|indict\w+|sentenced|convicted|pleads? guilty|pleaded guilty|found guilty|jailed|manhunt|suspects?|wanted|killed|kills|shot|shoots|shooting|"
    r"stabb\w*|murder\w*|homicide|manslaughter|robber\w*|robbed|burglar\w*|assault\w*|kidnap\w*|abduct\w*|rape\w*|sexual abuse|abused|traffick\w+|fraud\w*|scam\w*|smuggl\w+|seiz\w+|"
    r"raid(?:s|ed)?|gunm[ae]n|carjack\w*|arson|beaten|beats|slain|massacre|hostages?|extort\w*|bribery|embezzl\w+|laundering|poach\w+|"
    r"fir\b|police|cops|detained|custody|deport\w+|ICE\b|fugitive|inmate|prison riot|escap\w+|"
    r"found dead|bod(?:y|ies) (?:found|discovered|recovered)|body of|remains (?:found|discovered)|death investigation|suspicious death|homicide investigation|reward|crime stoppers|accused of|intoxicated|dui|drunk driv\w+|amber alert|missing child|sentences|jail|prison|judge|trial|sentenc\w+|remand\w*|bail|verdict|killing|killings|killer|convict\w+|explosives?|explosive devices?|weapons?|gun parts|firearms?|discharged|missing|aangehouden|overval\w*|arson\w*|shootings?|attack(?:s|ed)?|locked up|injured|thugs?|brawl|home invasion|pipe bomb|bomb threats?|bomb|lockdown|swat|standoff|hit-and-run|overdose\w*|dealer\w*|drugs?|fentanyl|cocaine|"
    r"gang\w*|sniper|threatened|threats?|stalk\w+|harass\w+|trespass\w*|vandal\w*|looting|looted|graffiti|hate crime|swastika|antisemit\w+|bomb scare)\b", re.I)
_THEFT = re.compile(r"\b(?:stolen|theft|thieves|steal|steals|stole)\b", re.I)
_THEFT_SERIOUS = re.compile(r"\b(?:statues?|monuments?|sculptures?|plaques?|bronze|transformers?|manholes?|police|arrest\w*|suspects?|charged|jewel\w*|cash|\$\s?\d|£\s?\d|€\s?\d|rs\.?\s?\d|million|billion|vehicles?|cars?|trucks?|armed|gun|ring|gang|burglar\w*|robber\w*|catalytic|cattle|copper|cable|crypto)\b", re.I)
_QUIRKY = re.compile(r"\b(?:gnomes?|garden ornaments?|roundabout|dumped in bins|leaving residents|tabby|kitten|puppy|cat stuck|stuck in (?:a )?(?:tree|drain)|sneaks under|horse rescued|septic tank|goat|alpaca|alligators?|rescues? (?:a |an )?(?:dog|cat|puppy|kitten|horse|cow|deer)|llama|pumpkin|snowman|santa (?:claus|hats?|run|sleigh|parade|visits?)|nativity|inflatable|k-?9|police dog|storm drain|stuck in a|owl|deer|elk|rhino|whale|dolphin|seal pup|squirrel|raccoon)\b", re.I)
_WAR = re.compile(
    r"\b(?:bomb\w*|tankers?|seafarers?|sailors?|merchant (?:ship|vessel)s?|friendly fire|f-?16s?|projectiles?|rockets?|f-?16s?|downed|russia|russians?|ukrainian|iranian|israeli|houthis?|idf|us forces|u\.s\. forces|iranian|palestinian|gaza|kyiv|kharkiv|zaporizhzhia|sloviansk|donetsk|odesa|lebanon|yemen|sudan|syria|hormuz|"
    r"fatalities|mine attack|airstrikes?|air strikes?|missiles?|drones?|shell(?:ing|ed)|artillery|bombard\w+|troops|soldiers|military|army|forces|offensive|frontline|front line|ceasefire|truce|"
    r"war|invasion|invade\w*|invaded|battle|clashes|insurgen\w+|militants?|rebels?|jihadist\w*|terror\w*|hezbollah|hamas|houthis?|idf|navy|naval|blockade|warship|fighter jets?|"
    r"strikes? (?:on|in|near|kill\w*|hit|target\w*)|attacks? (?:on|in|near|kill\w*|hit|target\w*|a mine|by)|ballistic|nuclear|sanctions|hostages?|annex\w*|occupation|killed in (?:gaza|ukraine|lebanon|syria|sudan|yemen|iran))\b", re.I)
_WAR_KIN = re.compile(r"\b(?:airstrikes?|air strikes?|missiles?|drones?|shell(?:ing|ed)|artillery|bomb\w*|rockets?|gunm[ae]n|militants?|terrorists?|ceasefire|offensive|invasion|attacked|downs?|downed|shot down|intercept\w*|casualt\w+|killed|fatalities)\b", re.I)
_WAR_HARM = re.compile(r"\b(?:killed|kills|dead|dies|died|injur\w+|wounded|casualt\w+|massacre|hostages?|abduct\w*|kidnap\w*|fatalit\w+|destroyed|missing)\b", re.I)
_WAR_ACT = re.compile(r"\b(?:downing|strike|strikes|struck|attack|attacks|attacked|killed|kills|hit|hits|shelled|shelling|bombed|bombing|destroyed|downed|shot down|intercept\w*|advance\w*|captur\w+|seiz\w+|invade\w*|launch(?:es|ed)?|fired|fires|wounded|dead|dies|casualt\w+|offensive|ceasefire|truce|blockade)\b", re.I)
_CYBER_CORE = re.compile(r"\b(?:cyber-?attacks?|cyber attacks?|cyber incident|cyber breach|ransomware|data breach|data leak|breached|breach|hackers?|hacked?|hacking|hacks\b|malware|phishing|vulnerabilit\w+|zero-?day|ddos|spyware|botnet|infostealer|leaked data|stolen data|encryption|backdoor|cve-\d+)\b", re.I)
_CYBER_REAL = re.compile(
    r"\b(?:cyber-?attacks?|cyber attacks?|cyber incident|hit|hits|suffers?|suffered|struck|targets?|targeted|disrupt\w*|knocked|offline|taken offline|breach(?:ed|es)?|leak(?:ed|s)?|steal\w*|stole|stolen|exploit\w*|compromis\w+|"
    r"ransomware|expos\w+|vulnerabilit\w+|zero-?day|attack\w*|claims?|discloses?|confirms?|patch\w*|ddos|infect\w+|malware|backdoor|campaign|hackers?)\b", re.I)
_CYBER_PREVENT = re.compile(r"\b(?:warnings? of|warns? of|fears? of|must|should|needs? to|preparedness|prepar\w+|attractive target|considers?|strategy|stockpil\w+|ready for|lagging|calls? for|urges?|expert|consultant|founder|secure|strengthen\w*)\b", re.I)
_DISEASE_CORE = re.compile(r"\b(?:outbreaks?|epidemics?|pandemic|measles|ebola|cholera|mpox|monkeypox|new cases|case count|cases of|flu cases|bird flu|h5n1|avian flu|dengue|malaria|polio|tuberculosis|covid|flu|salmonella|listeria|e\. ?coli|scabies|meningitis|hepatitis|rabies|anthrax|plague|virus|infections?|contaminat\w+|(?:food|product|cakes?|meat|cheese|milk|salad|produce|eggs?) recalls?)\b", re.I)
_DISEASE_REAL = re.compile(r"\b(?:\d[\d,\.]*|death|deaths|died|dies|dead|killed|alert|spread\w*|surge\w*|widen\w*|confirm\w*|first|rise\w*|rises|new cases|reports?|reported|outbreak|issues?|warns?|declared|hospitali[sz]ed|quarantine|recall\w*)\b", re.I)
_UNREST_CORE = re.compile(r"\b(?:protest\w*|riot\w*|demonstrat\w+|clash\w*|unrest|rall(?:y|ies)|march(?:es|ed)?|strike|strikes|stampede|tear gas|uprising|mutiny|blockade)\b", re.I)
_UNREST_REAL = re.compile(r"\b(?:police|arrest\w*|injur\w+|killed|dead|died|tear gas|shot|shooting|violence|violent|clash\w*|riot\w*|erupt\w*|detain\w*|ICE\b|stormed|torch\w*|set fire|trapped|demand|gather|(?:thousands?|hundreds?|dozens?|tens of thousands|\d[\d,]*) (?:of )?(?:people |workers |students |residents |farmers |protesters )?(?:protest\w*|march\w*|rall\w+|demonstrat\w+|strik\w+)|protesters?|rall(?:y|ies)|march(?:es|ed)?|terror\w*|attack\w*|swarm\w*)\b", re.I)
_UNREST_NOT = re.compile(r"\b(?:training|drill|exercise|billboard|simulation|platoons?)\b", re.I)
_INFRA_CORE = re.compile(r"\b(?:power (?:outages?|cuts?)|load-?shedding|outages?|blackouts?|gas leaks?|water main|boil[- ]water|grid|substation|pipeline|internet (?:outage|shutdown|disruption)|cable cut|sinkhole|bridge (?:closed|collapse)|road closed|closures?)\b", re.I)
_POL_ACTOR = re.compile(r"\b(?:president|prime minister|pm\b|chancellor|premier|governor|mayor|minister|secretary|attorney general|senator|senate|congress\w*|parliament|white house|kremlin|pentagon|state department|"
    r"supreme court|court|nato|\bun\b|united nations|european union|eu\b|trump|biden|putin|zelensk\w+|netanyahu|xi jinping|macron|starmer|modi|erdogan|speaker|cabinet|lawmakers?|embassy|ambassador|treasury|fed\b|police chief)\b", re.I)
_POL_ACT = re.compile(r"\b(?:signs?|signed|orders?|ordered|bans?|banned|vetoes|veto|resigns?|resigned|fired|appoints?|appointed|names?|nominates?|nominated|sworn|announces?|announced|"
    r"declares?|declared|sanctions?|imposes?|imposed|approves?|approved|passes|passed|votes?|voted|rejects?|rejected|naming|picks?|picked|hires?|hired|blocks?|blocked|summons?|expels?|expelled|leave|leaves|"
    r"strikes? (?:a )?deal|shutdown|impeach\w*|indict\w*|arrest\w*|extradit\w+|treaty|tariffs?|embargo|election|elected|wins|loses|results?|deport\w+|pardons?|commut\w+|ousted|steps down|quits)\b", re.I)
_MARKET_CORE = re.compile(r"\b(?:stocks?|shares|index|nasdaq|dow|s&p|ftse|nikkei|dax|sensex|nifty|oil|crude|brent|gold|silver|bitcoin|ethereum|crypto\w*|dollar|euro|yen|yuan|rupee|yields?|treasur\w+|(?:interest|mortgage|exchange|inflation|unemployment) rates?|inflation|cpi|gdp|tariffs?|prices?|markets?|wall street|currency|bank|banks)\b", re.I)
_MARKET_MOVE = re.compile(r"\b(?:fall|falls|fell|drop|drops|dropped|plunge\w*|surge\w*|rise|rises|rose|jump\w*|slump\w*|tumble\w*|rall(?:y|ies|ied)|record|hike\w*|cuts?|halts?|crash\w*|selloff|sell-off|volatil\w+|soar\w*|spike\w*|sink\w*|collapse\w*|default\w*|freez\w+|bankrupt\w*|reach(?:es)?|hits?|tops?|climbs?|slows?|accelerates?|eases)\b", re.I)
_OBIT = re.compile(r"\b(?:dies at \d+|dies aged \d+|died at \d+|died aged \d+|dead at \d+|has died|have died|passes away|passed away|obituary|dies,|dies after|dies suddenly|dies from|dies of|dies in|dies\b)\b", re.I)
_OBIT_INCIDENT = re.compile(r"\b(?:killed|shot|stabbed|murdered|crash|collision|run over|runs over|struck|hit by|fire|fell|fall|drown\w*|attack|collaps\w+|explosion|fight|suicide|police|arrested|held|driver)\b", re.I)
_UAP = re.compile(r"\b(?:ufos?|uaps?|unidentified (?:aerial|flying|anomalous)|flying saucers?|aliens?|extraterrestrial|alien|orbs?|mufon|non-human|nhi)\b", re.I)
_SPACE = re.compile(r"\b(?:geomagnetic|solar flare|solar storm|coronal|cme\b|space weather|aurora|sunspot|radio blackout|asteroid|meteor\w*|fireball|comet|rocket|launch|satellite|re-?entry|spacecraft|iss\b|nasa|spacex|starship|orbit)\b", re.I)
_FAITH = re.compile(r"\b(?:church|mosque|synagogue|temple|cathedral|pope|vatican|priest|pastor|imam|rabbi|bishop|christians?|muslims?|jews?|jewish|hindu\w*|sikh\w*|buddhist\w*|religio\w+|worshipp?ers?|pilgrim\w*|blasphemy|persecut\w+)\b", re.I)
_FAITH_REAL = re.compile(r"\b(?:attack\w*|arson|burn\w*|vandal\w*|killed|dead|shot|arrest\w*|bomb\w*|ban\w*|persecut\w+|clash\w*|desecrat\w+|threat\w*|police|abuse\w*|raid\w*|hate crime|stabb\w*|shooting|protest\w*|injur\w+|charged|convicted)\b", re.I)
_GOSSIP = re.compile(r"\b(?:admits?|slams?|taunts?|trade taunts|embarrass\w*|mocks?|roasts?|reacts?|fumes?|claps back|shades?|jabs?|spat|feud|bashes|blasts)\b", re.I)
_SCANDAL = re.compile(r"\b(?:corruption|bribe\w*|embezzl\w+|fraud|misconduct|cover-?up|scandal|whistleblower|resign\w*|fired|sacked|suspended)\b", re.I)
_SCANDAL_REAL = re.compile(r"\b(?:arrest\w*|charged|indict\w+|resign\w*|fired|sacked|suspended|probe|investigat\w+|raid\w*|convicted|sentenced|accused|admits?|admitted|leave|ousted)\b", re.I)


def _n(t):
    return re.sub(r"\s+", " ", t or "").strip()


_FIRE_INC = re.compile(r"\b(?:(?:house|home|apartment|building|warehouse|commercial|structure|mulch|brush|grass|vegetation|vehicle|car|truck|moped|forest|barn|factory|church|school|hotel|restaurant|store|mall|garage|shed|bus|boat|tent|market|flat|godown|cliff[- ]?top|mill|landfill|refinery|pipeline|tank) fires?|fires? (?:crews?|department|service|brigade|broke|breaks|destroy\w*|damage\w*|gut\w*|rip\w*|sweep\w*|spread\w*|forc\w+|erupt\w*|hits|engulfs?|leaves?|sends?)|fire in [a-z]+|fire at (?:a|an|the) (?:school|home|house|apartment|building|warehouse|factory|store|mall|church|mosque|temple|hotel|restaurant|market|plant|complex)|firefighters?|blaze|(?:catch(?:es)?|caught) fire|set (?:on )?fire|on fire (?:in|at|near)|veld ?fires?|grass ?fires?)\b", re.I)


_POLICE_CTX = re.compile(r"\b(?:police|officers?|deputies|sheriff\w*|swat|kpd|nypd|lapd|court|judge|sentence[sd]?|jailed|prosecutors?|arrest\w*|warrants?)\b", re.I)
_MIL_CTX = re.compile(r"\b(?:russian?|ukrain\w+|military|army|troops|soldiers?|israel\w*|iran\w*|houthis?|hamas|hezbollah|idf|nato|missiles?|airstrikes?|war|gaza|rsf|pakistan\w*|taliban|junta|separatists?|insurgents?|militants?|terroris\w+|cartel\w*|hostages?|gunmen)\b", re.I)
_HARD = re.compile(r"\b(?:how you can|how to help|jaw-dropping|explosive new report|(?:was|were) hiding|previously hidden|the ordeal of|ordeal of|offers? a glimpse|glimpse into|operation santa|supports? families of|toy drive|turn-in events?|hosting (?:a |an )?(?:gun|toy|food|coat|blood)|news brief|news roundup|news wrap|news digest|top stories|morning brief|evening brief|morning briefing|evening briefing|bulletin|\w+ talk\s*:|to prevent (?:recurring|future|further|more)|stricter (?:enforcement|rules|laws|penalties)|(?:experts?|analysts?|professors?|activists?) (?:advocates?|urges?|calls?)|became a hero|was proven|baseless|propaganda|exit door|chair under threat|response will be (?:greater|stronger)|massacre (?:site|memorial|museum|anniversary)|in doubt|establishes? (?:an? )?(?:\w+ )?(?:group|commission|task force|committee|mechanism)|cost of \w+:|disbursement|delivery of homes|(?:slams?|hits out at|lashes out at|blasts|takes? a dig at|mocks?|taunts?)\s+(?:the\s+)?(?:cong\w*|bjp|aap|tmc|opposition|govt|government|centre|pm|modi|trump|biden|democrats?|republicans?|labou?r|tories|minister|mps?|mlas?|leaders?|party)|rejects? (?:\w+[\u2019']s |the )?claims?|(?:after|since|following) (?:the )?(?:january|february|march|april|may|june|july|august|september|october|november) (?:\w+ )?(?:attack|shooting|fire|incident|killings?)|sues?|sued|lawsuit|compensation|insurer|insurance polic\w+|liabilit\w+|tribunal|MACT|fish fry|fundrais\w+|gofundme|donat\w+|vigils?|candlelight|funeral expenses|farewell|laid to rest|last respects|burial|campaigns? for|petitions?|tougher penalt\w+|unveils?|showcases?|new data|data shows?|report finds|survey|audience|woke|antifa|is (?:right|wrong) to|then (?:he |she )?(?:gets|got) arrested|then (?:faced|fined|hit|realis\w+|realiz\w+)|picking up the pieces|trauma that|sleepless|reparations?|wants|fire hall|revenue|backs|holding up|delays? in|morning brief|evening brief|daily brief|newsletter|speaks? (?:for|out|exclusively)|live on tv|goes viral|talks? (?:about )?wildfire|makers|manufacturers?|race to build|home-grown|the full story|the lessons?|annually|unacceptable|statement by the)\b|^the full story|\b(?:congressm[ae]n|senator|mayor|governor)\b.{0,25}\btalks?\b|\bhelp fund\b|\bSh\d+bn\b", re.I)
_HAZ_EVT = re.compile(r"\b(?:flood\w*|storms?|wildfires?|bushfires?|tornado\w*|hurricane|typhoon|cyclone|blizzard|landslides?|mudslides?)\b", re.I)
_HAZ_CUE = re.compile(r"\b(?:amid|after|due to|during|hit by|hits|swamp\w*|cut off|stranded|rescued|rescues?|evacuat\w+|evacuees?|killed|dead|died|injur\w+|damage\w*|submerged|closed|escape\w*|washed|inundat\w*|displac\w+|victims?|trapped|destroy\w*|knocked out|outages?)\b", re.I)
_HAZ_FUTURE = re.compile(r"\b(?:expected|could|may|might|will|threat|risk|concerns?|prepare\w*|ahead of|forecast\w*|drill|funding|appeals?)\b", re.I)


_HAZ_MISC = re.compile(r"\b(?:hooch|spurious liquor|toxic liquor|died crossing|drown(?:ed|ing|s)?|migrants?\b.{0,30}\b(?:died|dead|drown\w*))\b", re.I)


def hazard_incident(t):
    """A real flood/storm/wildfire event happening or just happened (not a forecast, plan or drill), e.g. 'Alligator found under truck amid Lake Monroe flooding'."""
    return bool(_HAZ_EVT.search(t) and _HAZ_CUE.search(t) and not _HAZ_FUTURE.search(t))


_ANIMAL = re.compile(r"\b(?:animals?|elephants?|rhinos?|lions?|deer|wolf|wolves|cats?|dogs?|tigers?|cubs?|leopards?|alligators?|crocodiles?|monkeys?|bears?|horses?|cattle|cows?|birds?|puppy|puppies|kittens?|wildlife)\b", re.I)
_HUMAN = re.compile(r"\b(?:man|woman|men|women|child|children|boys?|girls?|people|persons?|teen\w*|police|officers?|deputies|owners?|residents?|workers?|farmers?|hikers?|swimmers?|drivers?|passengers?|victims?|babies|baby|mother|father|couple|family|arrest\w*|charged|suspects?|sitter|sheriff|accused|shoot\w*|stabb\w*|shot|uncle|aunt|niece|nephew|brother|sister|grandmother|grandfather|intruder|inmate|prisoner|wife|husband|son|daughter|mom|dad)\b", re.I)


# Dec 5 2026 (CD-111 v2): a concrete violent / legal / hazard incident outranks the sport, entertainment and lifestyle vetoes
# ("Career criminal accused of shooting rapper inside NYC barbershop", "South African golfer jailed 40 years for smuggling cannabis").
_INC_VIOL = re.compile(r"\b(?:shot (?:dead|and killed|to death)|shooting|shootings|shoots|stabb(?:ed|ing)|stabs|murder(?:ed|s)?|homicides?|slain|gunmen|gunman|gunfire|kidnapp?(?:ed|ing)|abduct(?:ed|ion)|"
                       r"(?:killed|kills|dead|dies|died|injured|wounded|hospitali[sz]ed)\b)", re.I)
_INC_LEGAL = re.compile(r"\b(?:(?:qualified|aggravated|felony|first-degree|second-degree|attempted) (?:homicide|murder)|homicide (?:case|trial|investigation)|murder (?:trial|charges?|case|suspect)|arrested|charged with|charged after|accused of|sentenced|jailed|convicted|indicted|pleads? guilty|pleaded guilty|manhunt|cyber-?attack|ransomware|data breach)\b", re.I)
_INC_VICTIM = re.compile(r"\b(?:man|woman|men|women|boy|girl|child|children|teen\w*|people|police|cops|officers?|deputies|suspect|victims?|driver|passengers?|residents?|worker|workers|inside|outside|bar|club|barbershop|home|house|school|street|mall|store|shop|attack)\b", re.I)
_SPORT_FIG = re.compile(r"\b(?:shooting (?:guard|percentage|touch|stroke|slump|woes|struggles)|killed it|dead in the water|dead heat|dies down|die-hard|killing spree of (?:goals|points)|shot clock)\b", re.I)


# ": why ..." / ": how ..." explainers and headlines that end in an interview quote are features, unless they report a death, injury or arrest
_EXPLAINER = re.compile(r":\s*(?:why|how)\b|:\s*[\"\u201c\u2018'][^\"\u201d\u2019']{6,120}[\"\u201d\u2019']\s*$|\b(?:why|how)\b[^.!]{0,80}\b(?:differs?|works?|happened|matters?)\b", re.I)


def incident(t):
    """A concrete violent, legal or cyber incident with a human or place context (not a figure of speech from sport)."""
    if _SPORT_FIG.search(t):
        return False
    return bool((_INC_LEGAL.search(t)) or (_INC_VIOL.search(t) and _INC_VICTIM.search(t)))


_ARMED = re.compile(r"\b(?:bandits?|insurgents?|militants?|terroris\w+|jihadists?|rebels?|massacre|bloodbath|hostages?|herders|paramilitar\w+|(?:plateau|benue|zamfara|kaduna|borno|katsina|kwara|niger state|southern kaduna)\b.{0,20}\b(?:attacks?|killings?|violence)|"
                    r"attacks?\s+(?:at|on|in)\s+(?:a |the )?(?:\w+ )?(?:mine|base|checkpoint|camp|convoy|village|villages|army post|military)|troops|soldiers?|frontline)\b", re.I)
_ANIMAL_ATTACK = re.compile(r"\b(?:tigers?|lions?|lioness(?:es)?|leopards?|bears?|sharks?|crocodiles?|alligators?|snakes?|wolf|wolves|elephants?|hippos?|cane corsos?|pit ?bulls?|bull|buffalo|cobras?)\b.{0,60}\b(?:kill\w*|mauled?|attack\w*|bit|bitten|dies|died|death|fatal\w*|search operation|missing|escap\w+)\b|"
                            r"\b(?:kill\w*|mauled?|attack\w*|bitten|death|fatal\w*)\b.{0,60}\b(?:by|from|of) (?:a |an |the |\d+ |two |three |four )?(?:tigers?|lions?|leopards?|bears?|sharks?|crocodiles?|alligators?|snakes?|wolf|wolves|elephants?|dogs?|cane corsos?)\b", re.I)
_VEH_FIRE = re.compile(r"\b(?:truck|car|bus|vehicle|tanker|lorry|van|tram|train|trailer|motorcycle|moped)\b.{0,40}\b(?:fire|blaze|burn\w*|flames)\b|\b(?:fire|blaze)\b.{0,30}\b(?:truck|car|bus|vehicle|tanker|lorry|van|tunnel|highway|expressway|spillway|bridge)\b", re.I)
_ROAD_ACC = re.compile(r"\b(?:road|traffic|rail|train|industrial|work(?:place)?|construction|non-?combat\w*|training|mining|aviation|plane|boat|hit-and-run) (?:accidents?|crash\w*|collisions?)\b|\bhit-and-run\b|\baccident\b", re.I)
_FUGITIVE = re.compile(r"\b(?:fugitive|manhunt|on the run|escape\w* (?:from )?(?:prison|jail|custody)|(?:prison|jail) (?:break|escape)|escaped (?:prisoner|inmate|convict)s?|search(?:ing)? for (?:the |an? )?(?:\w+ )?ex-\w+|cinematic escape)\b", re.I)


def _prefer(t, key):
    """The category a headline clearly belongs to when its stored one is a known misfile (None = no strong opinion)."""
    if re.search(r"\bexecut(?:ed|es|ion)\b.{0,60}\b(?:terrorist|killer|murderer|inmate|prisoner|convicted|condemned|psychiatrist|ex-\w+)\b|\b(?:US|U\.S\.|state) executed\b|\bcarries? out (?:the )?(?:lawful )?sentence\b", t, re.I):
        return "crime"
    if _ANIMAL_ATTACK.search(t) and not _ROAD_ACC.search(t) and (_HUMAN.search(t) or re.search(r"\b(?:shark|tiger|lion\w*|leopard|bear|crocodile|alligator|elephant)\b.{0,30}\battack", t, re.I)):
        return "hazard"
    if _VEH_FIRE.search(t) and (_HARM.search(t) or re.search(r"\b(?:tunnel|highway|expressway|traffic|lane|closure|closed|spillway|bridge)\b", t, re.I)):
        return "wreck"
    if _ROAD_ACC.search(t) and _HARM.search(t) and not _ARMED.search(t):
        return "wreck"
    if _ARMED.search(t) and (_HARM.search(t) or _WAR_ACT.search(t)) and not _POLICE_CTX.search(t):
        return "conflict"
    if _HAZ_MISC.search(t) and not _WX_CORE.search(t) and not _FIRE_INC.search(t) and not _POLICE_CTX.search(t):
        return "hazard"
    if _FUGITIVE.search(t) and not _WAR.search(re.sub(r"terroris\w+", "", t, flags=re.I)):
        return "crime"
    return None


def ok_for(key, t, rank=0):
    """True when the (neutralized) headline supports category `key`."""
    k = key
    if k == "quake":
        return bool(_QUAKE.search(t))
    if k in ("weather", "hazard"):
        if _FIRE_INC.search(t) or hazard_incident(t) or _HAZ_MISC.search(t):
            return True
        core = _WX_CORE.search(t) or _QUAKE.search(t)
        if k == "hazard" and not core and re.search(r"\b(?:evacuat\w+|casualt\w+|emergency services|ruptured|gas main|firefighters?|fire (?:crews?|department|brigade)|blaze|fire\b|hazmat|explosions?|lockdown|collaps\w+|sinkhole|gas leak|power outage|outage|toxic|chemical|spill)\b", t, re.I) and (_HARM.search(t) or re.search(r"\b(?:evacuat\w+|ruptured|blaze|fire|explosions?|gas leak|outage|spill|collaps\w+)\b", t, re.I)):
            return True
        if not core:
            return bool(k == "hazard" and (_CYBER_CORE.search(t) is None) and re.search(r"\b(?:contaminat\w+|toxic|chemical|radiation|spill|poison\w*|gas leak|sinkhole|heat|cold|smog|air quality|hazmat|bear|shark|snake|crocodile|alligator|wolf|dog attack|mauled)\b", t, re.I) and (_HARM.search(t) or re.search(r"\b(?:warning|alert|advisory|recall)\b", t, re.I)))
        if _WX_SEVERE.search(t):
            return True
        if _FORECAST.search(t):
            return bool(re.search(r"\b(?:warning|advisory|emergency|killed|dead|injur\w+|damage\w*|destroy\w*|evacuat\w+)\b", t, re.I))
        return bool(_WX_IMPACT.search(t) or _HARM.search(t))
    if k == "wreck":
        if not _WRECK_CORE.search(t):
            return False
        return bool(_HARM.search(t) or re.search(r"\b(?:crash\w*|collision|collided|derail\w*|capsiz\w+|sank|sinks|ran aground|explosions?|blasts?|gas leak|spill|collaps\w+|plunge\w*|overturn\w*|blaze|burst|(?:catch(?:es)?|caught) fire|on fire)\b", t, re.I) or _VEH_FIRE.search(t))
    if k == "crime":
        if not _CRIME_STRONG.search(t) and not (_THEFT.search(t) and _THEFT_SERIOUS.search(t)):
            return False
        if _QUIRKY.search(t) and not re.search(r"\b(?:killed|shot|stabb\w*|murder\w*|arrest\w*|charged|assault\w*|rape\w*)\b", t, re.I):
            return False
        return True
    if k == "conflict":
        if _POLICE_CTX.search(t) and not _MIL_CTX.search(t):
            return False
        try:
            import war_cue as _WC
            if _WC.is_war(t) and (_WAR_KIN.search(t) or _WAR_ACT.search(t) or _WAR_HARM.search(t)):
                return True
        except Exception:
            pass
        return bool(_WAR.search(t) and (_WAR_KIN.search(t) or _WAR_ACT.search(t) or _WAR_HARM.search(t)))
    if k == "cyber":
        if not _CYBER_CORE.search(t) or _CYBER_PREVENT.search(t):
            return False
        if not re.search(r"\b(?:cyber-?attacks?|cyber attacks?|cyber incident|cyber breach|ransomware|data breach|data leak|breached|breach|hackers?|hacked?|hacking|malware|phishing|zero-?day|ddos|spyware|botnet|infostealer|leaked data|stolen data|backdoor|cve-\d+)\b", t, re.I) and not re.search(r"\b(?:software|flaws?|cve|patch\w*|exploit\w*|security|critical|microsoft|windows|cisco|linux|server|router|firmware|encryption|api|code|chrome|android|ios|apple|google|vmware|fortinet|ivanti|citrix|oracle|sap)\b", t, re.I):
            return False
        if re.search(r"\b(?:state of cyber\w*|age of AI|cyber\s?security (?:month|awareness|strategy|bill|act|law|workforce|jobs|skills|market|spending|training))\b", t, re.I):
            return False
        return bool(_CYBER_REAL.search(t))
    if k == "disease":
        return bool(_DISEASE_CORE.search(t) and _DISEASE_REAL.search(t))
    if k == "unrest":
        if _UNREST_NOT.search(t):
            return False
        return bool(_UNREST_CORE.search(t) and _UNREST_REAL.search(t))
    if k == "infra":
        return bool(_INFRA_CORE.search(t))
    if k == "politics":
        return bool(_POL_ACTOR.search(t) and _POL_ACT.search(t)) and not _GOSSIP.search(t)
    if k == "markets":
        return bool(_MARKET_CORE.search(t) and _MARKET_MOVE.search(t))
    if k == "deaths":
        return bool(_OBIT.search(t)) and not _OBIT_INCIDENT.search(t)
    if k == "uap":
        return bool(_UAP.search(t))
    if k == "space":
        return bool(_SPACE.search(t)) and not re.search(r"\b(?:solar (?:plant|farm|panels?|power|energy)|bankrupt)\b", t, re.I)
    if k == "faith":
        return bool(_FAITH.search(t) and _FAITH_REAL.search(t))
    if k == "scandal":
        return bool(_SCANDAL.search(t) and _SCANDAL_REAL.search(t))
    if k == "people":
        return bool(_POL_ACTOR.search(t) and _POL_ACT.search(t))
    return False


# first supported category wins when the stored one is not supported (more specific beats first)
_ORDER = ("quake", "cyber", "disease", "weather", "wreck", "hazard", "conflict", "unrest", "crime", "infra", "uap", "space", "markets", "faith", "politics", "scandal", "deaths")


def _incident_text(t):
    return bool(_HARM.search(t) or _CRIME_STRONG.search(t) or _WX_IMPACT.search(t) or _WAR_ACT.search(t))


# Station self-promotion of its own show / podcast / program is not a news incident
# (e.g. "FOX 10 Phoenix publishes FOX 10 Talks, Payson, AZ, USA"). A real incident
# in the same headline (killed, shot, crash, ...) is not treated as a promo.
_PROMO_ACT = re.compile(
    r"^\s*(?P<left>.{2,80}?)\s+(?:publishes|presents|launches|premieres|debuts)\s+(?P<right>.+?)\s*$",
    re.I,
)
_PROMO_SHOW = re.compile(
    r"\b(?:talks|podcasts?|(?:tv\s+)?specials?|(?:tv\s+)?programs?|(?:tv\s+)?shows?)\b",
    re.I,
)
_PROMO_SHOW_EXCEPT = re.compile(
    r"\b(?:special|specials)\s+(?:report|coverage|election|forces|session|counsel|ops|operation|prosecutor|master)\b",
    re.I,
)
_BRAND_STOP = {"the", "a", "an", "and", "of", "in", "on", "for", "to", "its", "own", "new", "at", "by"}

def _brand_toks(s):
    return {t.lower() for t in re.findall(r"[A-Za-z]+|\d+", s or "") if t.lower() not in _BRAND_STOP and (t.isdigit() or len(t) >= 2)}

def station_self_promo(t):
    """True when a station is advertising its own show, podcast or program."""
    if not t or _PROMO_SHOW_EXCEPT.search(t):
        return False
    m = _PROMO_ACT.search(re.sub(r"\s+", " ", t).strip())
    if not m or not _PROMO_SHOW.search(m.group("right")):
        return False
    if incident(t) or _STRONG_HARM.search(t):
        return False
    left, right_head = _brand_toks(m.group("left")), _brand_toks(re.split(r"\s*,\s*", m.group("right"), maxsplit=1)[0])
    share = left & right_head
    if not share:
        return False
    return bool({x for x in share if not x.isdigit()}) or len(share) >= 2


@lru_cache(maxsize=20000)
def _verdict(title, key, rank, src_flag):
    raw = re.sub(r"^\s*(?:video|watch|replay|photos?|live|live updates?|breaking|update|updated|just in|developing)\s*[:|\-–—]\s*", "", _n(title), flags=re.I)
    _q = re.match(r"^\s*[\u2018'\u201c\"][^\u2019'\u201d\"]{3,120}[\u2019'\u201d\"]:?\s*(.+)$", raw)
    if _q and (_CRIME_STRONG.search(_q.group(1)) or _HARM.search(_q.group(1))):
        raw = re.sub(r"^(?:this|it|that) (?:was|is) (?:the |a |an )?", "", _q.group(1), flags=re.I)   # a quote lead-in ('I am not X:', '"They are shooting at him": this was the kidnapping of ...') does not hide a real court/crime/incident headline
    # "... : 5 things to know Saturday" / "| What to know" is a roundup tag on a real headline, not a feature
    raw = re.sub(r"\s*[:|\-\u2013\u2014]\s*(?:\d+|five|four|three|six|seven|ten) (?:things|stories|takeaways|key points|facts)(?: to know| you need to know)?(?: (?:today|tonight|tomorrow|this (?:morning|evening|weekend)|monday|tuesday|wednesday|thursday|friday|saturday|sunday))?\s*$", "", raw, flags=re.I)
    t = _n(neutralize(raw))
    if not raw:
        return (False, key, "empty headline")
    if src_flag == 2:
        return (False, key, "opinion / lifestyle source")
    if station_self_promo(raw) or station_self_promo(t):
        return (False, key, "station self-promotion of its own show, podcast or program")
    haz_inc = hazard_incident(t)
    if not haz_inc and _QUIRKY.search(raw) and not re.search(r"\b(?:killed|kills|mauled|dead|dies|died|arrest\w*|charged|attack(?:ed|s)?|shoot\w*|shot|injur\w+|stabb\w*|hospitali[sz]ed|crash\w*|robb\w+|kidnap\w*)\b", raw, re.I):
        return (False, key, "oddity / animal / human-interest item")
    if _HARD.search(raw):
        return (False, key, "not a news headline (opinion, aftermath, appeal, civil/policy item or digest)")
    if not haz_inc and _ANIMAL.search(raw) and not _HUMAN.search(raw) and not _FIRE_INC.search(raw):
        return (False, key, "oddity / animal / human-interest item")
    if _EXPLAINER.search(raw) and not _STRONG_HARM.search(t):
        return (False, key, "not a news headline (question, opinion, first person, advice, listicle or feature)")
    _q_only = bool(re.search(r"^\s*who (?:is|was|are|were)\b[^?]{0,80}\?|:\s*(?:what|which|where|when)\b[^?]{0,60}\?\s*$", raw, re.I)) and _STRONG_HARM.search(t) and not _FORMAT.search(re.sub(r"\?", ".", raw))      # "Who is X? Parolee killed in standoff...": the question mark is a hook, the incident is real
    if _FORMAT.search(raw) and not _q_only and not (haz_inc and re.search(r"\bevacuees?\b|\bevacuat\w+|\brescued\b", t, re.I) and not re.search(r"\?", raw)):
        return (False, key, "not a news headline (question, opinion, first person, advice, listicle or feature)")
    obit = bool(_OBIT.search(t)) and not _OBIT_INCIDENT.search(t) and not _VIOLENT_RESCUE.search(t)
    _sport_death = bool(re.search(r"\b(?:boxer|fighter|wrestler|player|athlete|runner|jockey|cyclist|rider|swimmer|diver|footballer|goalkeeper)\b.{0,40}\b(?:dies|died|dead|killed|death)\b", t, re.I))
    if _sport_death:
        return (True, key if key in ("deaths", "crime", "wreck") else "deaths", None)
    inc = incident(t)
    if _ENT.search(t) and not inc and not _VIOLENT_RESCUE.search(t) and not (key == "deaths" and obit):
        return (False, key, "sport / entertainment / lifestyle")
    if _ENT.search(t) and _VIOLENT_RESCUE.search(t) and not inc and not re.search(r"\b(?:arrested|charged|indicted|shot|stabbed|murdered|slain|killed|riot\w*|clash\w*|bomb\w*|hostage\w*|kidnap\w*|abduct\w*|evacuat\w+|stampede|assault\w*|rape\w*|gunman|gunmen|gunfire|tear gas|injured|wounded)\b", t, re.I):
        return (False, key, "sport / entertainment / lifestyle")
    if _SPORT_CTX.search(t) and not inc and not _STRONG_HARM.search(t) and key not in ("politics", "markets"):
        return (False, key, "sport / entertainment / lifestyle")
    if rank >= 7:
        return (True, key if key else "other", None)
    _ts = re.sub(r"\b(?:could|may|might)\b", " ", t, flags=re.I) if key == "uap" else t     # "Government could hold records on egg-shaped UFO" is UAP news, not a plan
    _pol = key == "politics" or (key in ("other", "") and _POL_ACTOR.search(t) and _POL_ACT.search(t) and not _GOSSIP.search(t))   # a legislature / head of state acting is political news even when the feed gave no tag
    if _SOFT.search(_ts) and not _SOFT_OVERRIDE.search(t) and not _pol:
        return (False, key, "soft story (policy, ceremony, promotion, aftermath, warning-of or plan)")
    if key == "deaths" and obit:
        return (True, "deaths", None)
    if obit and not _incident_text(t):
        return (True, "deaths", None)
    pref = _prefer(t, key)
    if pref and key not in ("quake", "cyber", "disease", "markets", "deaths", "uap", "space"):
        return (True, pref, None)        # each _prefer rule carries its own evidence (a real incident of that kind)
    if key and key not in ("other", "") and ok_for(key, t, rank):
        return (True, key, None)
    if key in ("politics", "scandal", "faith", "people") and (inc or re.search(r"\b(?:vandal\w*|booked for|set ablaze|torched)\b", t, re.I)):
        for k in ("crime", "unrest", "wreck", "hazard", "weather", "conflict"):
            if ok_for(k, t, rank):
                return (True, k, None)
    if key in ("politics", "scandal", "faith", "people", "markets", "uap", "space", "deaths"):
        return (False, key, "no concrete incident of its category in the headline")
    for k in _ORDER:
        if k != key and ok_for(k, t, rank):
            return (True, k, None)
    return (False, key, "no concrete incident of its category in the headline")


def _src_flag(sources, hosts):
    for s in sources or ():
        if s and _STRUCT_SRC.search(str(s)):
            return 1
    for h in hosts or ():
        if h and _OFFICIAL_HOST.search(str(h).lower().replace("www.", "")):
            return 1
    for s in sources or ():
        if s and _OPINION_SRC.search(str(s)) and not re.search(r"obituar", str(s), re.I):
            return 2
    return 0


def verdict(title, summary="", key="", rank=0, sources=(), hosts=()):
    """(ok, key, reason). See the module doc."""
    if not on():
        return (True, key, None)
    try:
        sf = _src_flag(tuple(sources or ()), tuple(hosts or ()))
        if sf == 1:
            return (True, key, None)
        return _verdict(title or "", (key or "").lower(), int(rank or 0), sf)
    except Exception:
        return (True, key, None)


def is_english(title):
    """False for a headline that is not in English (judged on its English translation instead); lenient when unsure.
    Dec 5 2026 (CD-111 v2): the translation engine's detector answers "auto" ("let the engine decide") for any long, telegraphic English headline with
    few function words ("Ukraine strikes key Russian explosives factory, ammunition depot, General Staff confirms"), and the old "foreign function words >= 2"
    rule fired on Spanish names ("Rojo de la Vega", "Clan del Golfo"); 17 live English headlines skipped the gate that way. A Latin-script headline is
    English unless foreign function words outnumber the English ones."""
    try:
        import re as _re
        import wire_translate as _T
        d = _T.detect(title)
        toks = _re.findall(r"[^\W\d_]+", (title or "").lower())
        en = sum(1 for x in toks if x in _T._EN)
        fw = sum(1 for x in toks if x in _T._ALLFW)
        if d == "en":
            return not (fw >= 2 and fw > en)
        if d == "auto":
            diac = sum(1 for x in toks if _re.search(r"[^\x00-\x7f]", x))
            return fw <= 1 and diac <= 0.2 * max(1, len(toks))
        return False
    except Exception:
        pass
    return True


@lru_cache(maxsize=60000)
def _fix_key(title, key):
    ok, k, _ = _verdict(title, key, 0, 0)
    return k if (ok and k) else key


def fix_key(title, key):
    """The category the headline supports when the stored one is wrong; the stored key whenever it is supported or nothing else is."""
    if not on() or not title or not key:
        return key
    try:
        return _fix_key(title, (key or "").lower())
    except Exception:
        return key
