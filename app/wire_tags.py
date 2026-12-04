"""Deterministic /wire tags (Matt t288u, Dec 2 2026): every story carries at least 5 hashtags, always in this order:

  1. LOCATION  - city, state/region, country (#Sanford #Florida #USA); #Global first when no place is known
  2. SUBJECT   - the beat (#Earthquake, #Crime, #Politics, #UFO #UAP, #Cyberattack ...)
  3. PEOPLE    - named public figures and officials (#DonaldTrump, #VladimirPutin, #ElonMusk)
  4. COMPANIES - named corporations, agencies, militaries, NGOs (#OpenAI, #NASA, #Pentagon, #NATO)
  5. VIRAL SEO - topic hashtags with reach (#BreakingNews #Alert #PublicSafety ...), at least one on every story

$0, no network, no LLM, no database: pure regex + small tables, memoized per story. Output is a list like ["#Tokyo", "#Japan", ...],
5 to 7 long, distinct, letters+digits only. Private individuals (crime victims, suspects, "John Smith, 34") are never tagged:
people come from the public-figure table, honorific + name ("Sen. Chuck Schumer") and "<Given name> <Surname> said/told ...".
"""
from __future__ import annotations
import re, unicodedata, zlib
from urllib.parse import quote

MIN_TAGS, MAX_TAGS = 5, 7
_CAPS = {"loc": 5, "subj": 2, "ppl": 2, "org": 2}

# ----------------------------------------------------------------------------------------------------------- formatting
_TAG_RE = re.compile(r"^#[A-Za-z][A-Za-z0-9]{1,29}$")

def pascal(s):
    """'Baja California' -> 'BajaCalifornia', "Côte d'Ivoire" -> 'CoteDIvoire'. '' when nothing usable remains."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    words = re.findall(r"[A-Za-z0-9]+", s)
    out = "".join(w if (w.isupper() and len(w) > 1) or any(c.isupper() for c in w[1:]) else w[:1].upper() + w[1:] for w in words)
    return out if re.match(r"^[A-Za-z]", out) else ""

def valid(tag):
    return bool(_TAG_RE.match(tag or ""))

# ----------------------------------------------------------------------------------------------------------- places
_US_ABBR = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado", "CT": "Connecticut",
    "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa",
    "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "NewHampshire",
    "NJ": "NewJersey", "NM": "NewMexico", "NY": "NewYork", "NC": "NorthCarolina", "ND": "NorthDakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "RhodeIsland", "SC": "SouthCarolina", "SD": "SouthDakota", "TN": "Tennessee",
    "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "WestVirginia", "WI": "Wisconsin",
    "WY": "Wyoming", "DC": "DC", "PR": "PuertoRico",
}
_US_NAME = {pascal(v).lower(): pascal(v) for v in _US_ABBR.values()}
_US_NAME.update({"districtofcolumbia": "DC", "washingtondc": "DC", "washingtonstate": "Washington"})

# tag: aliases (case-insensitive, matched on the whole place part or, for title scans, as whole words)
_COUNTRY_SRC = """
USA: united states of america|united states|u.s.a.|u.s.|usa|us|america
UK: united kingdom|great britain|britain|uk|u.k.
Canada: canada
Mexico: mexico
Cuba: cuba
Haiti: haiti
DominicanRepublic: dominican republic
Jamaica: jamaica
Bahamas: bahamas
Guatemala: guatemala
Honduras: honduras
ElSalvador: el salvador
Nicaragua: nicaragua
CostaRica: costa rica
Panama: panama
Colombia: colombia
Venezuela: venezuela
Ecuador: ecuador
Peru: peru
Bolivia: bolivia
Chile: chile
Argentina: argentina
Brazil: brazil
Paraguay: paraguay
Uruguay: uruguay
Guyana: guyana
Suriname: suriname
France: france
Germany: germany
Spain: spain
Portugal: portugal
Italy: italy
Greece: greece
Netherlands: netherlands|the netherlands|holland
Belgium: belgium
Luxembourg: luxembourg
Switzerland: switzerland
Austria: austria
Ireland: ireland
Denmark: denmark
Norway: norway
Sweden: sweden
Finland: finland
Iceland: iceland
Poland: poland
Czechia: czechia|czech republic
Slovakia: slovakia
Hungary: hungary
Romania: romania
Bulgaria: bulgaria
Serbia: serbia
Croatia: croatia
Bosnia: bosnia and herzegovina|bosnia
Slovenia: slovenia
Albania: albania
Kosovo: kosovo
Montenegro: montenegro
NorthMacedonia: north macedonia|macedonia
Moldova: moldova
Ukraine: ukraine
Belarus: belarus
Russia: russia|russian federation
Lithuania: lithuania
Latvia: latvia
Estonia: estonia
Cyprus: cyprus
Malta: malta
Turkey: turkey|turkiye|türkiye
Georgia: georgia
Armenia: armenia
Azerbaijan: azerbaijan
Israel: israel
Palestine: palestine|palestinian territories|gaza strip|gaza|west bank
Lebanon: lebanon
Syria: syria
Iraq: iraq
Iran: iran
Jordan: jordan
SaudiArabia: saudi arabia
Yemen: yemen
Oman: oman
Qatar: qatar
Bahrain: bahrain
Kuwait: kuwait
UAE: united arab emirates|uae|u.a.e.
Egypt: egypt
Libya: libya
Tunisia: tunisia
Algeria: algeria
Morocco: morocco
Sudan: sudan
SouthSudan: south sudan
Ethiopia: ethiopia
Somalia: somalia
Kenya: kenya
Uganda: uganda
Tanzania: tanzania
Rwanda: rwanda
DRC: democratic republic of the congo|dr congo|d.r. congo|drc
Congo: republic of the congo|congo
Angola: angola
Zambia: zambia
Zimbabwe: zimbabwe
Mozambique: mozambique
Madagascar: madagascar
Malawi: malawi
Namibia: namibia
Botswana: botswana
SouthAfrica: south africa
Nigeria: nigeria
Ghana: ghana
Senegal: senegal
Mali: mali
Niger: niger
Chad: chad
Cameroon: cameroon
IvoryCoast: ivory coast|cote d'ivoire|côte d'ivoire
BurkinaFaso: burkina faso
SierraLeone: sierra leone
Liberia: liberia
Guinea: guinea
Eritrea: eritrea
Djibouti: djibouti
Afghanistan: afghanistan
Pakistan: pakistan
India: india
Bangladesh: bangladesh
SriLanka: sri lanka
Nepal: nepal
Bhutan: bhutan
Myanmar: myanmar|burma
Thailand: thailand
Vietnam: vietnam|viet nam
Laos: laos
Cambodia: cambodia
Malaysia: malaysia
Singapore: singapore
Indonesia: indonesia
Philippines: philippines|the philippines
China: china|people's republic of china
HongKong: hong kong
Taiwan: taiwan
Japan: japan
SouthKorea: south korea|republic of korea
NorthKorea: north korea
Mongolia: mongolia
Kazakhstan: kazakhstan
Uzbekistan: uzbekistan
Turkmenistan: turkmenistan
Kyrgyzstan: kyrgyzstan
Tajikistan: tajikistan
Australia: australia
NewZealand: new zealand
PapuaNewGuinea: papua new guinea
Fiji: fiji
Samoa: samoa
Tonga: tonga
Vanuatu: vanuatu
SolomonIslands: solomon islands
Nauru: nauru
Greenland: greenland
"""
_COUNTRY = {}
for _ln in _COUNTRY_SRC.strip().splitlines():
    _tag, _al = _ln.split(":", 1)
    for _a in _al.strip().split("|"):
        _COUNTRY[_a.strip()] = _tag.strip()
_COUNTRY_TAGS = set(_COUNTRY.values())
# aliases too ambiguous to match inside running text (they stay valid as a whole location label)
_TEXT_SKIP = {"us", "america", "georgia", "jordan", "chad", "niger", "guinea", "congo", "wales", "panama", "turkey", "mali", "oman",
              "samoa", "tonga", "fiji", "peru", "chile", "cuba"}
_TEXT_SKIP -= {"panama", "peru", "chile", "cuba", "turkey", "oman", "mali", "fiji"}   # distinctive enough in a headline

# major cities: name -> (country tag, state/region tag or "")
_CITY_SRC = """
New York:USA:NewYork|Los Angeles:USA:California|Chicago:USA:Illinois|Houston:USA:Texas|Phoenix:USA:Arizona|Philadelphia:USA:Pennsylvania
San Antonio:USA:Texas|San Diego:USA:California|Dallas:USA:Texas|San Jose:USA:California|Austin:USA:Texas|Jacksonville:USA:Florida
San Francisco:USA:California|Seattle:USA:Washington|Denver:USA:Colorado|Boston:USA:Massachusetts|Miami:USA:Florida|Atlanta:USA:Georgia
Las Vegas:USA:Nevada|Detroit:USA:Michigan|Portland:USA:Oregon|Nashville:USA:Tennessee|Memphis:USA:Tennessee|Baltimore:USA:Maryland
Minneapolis:USA:Minnesota|New Orleans:USA:Louisiana|Orlando:USA:Florida|Tampa:USA:Florida|Charlotte:USA:NorthCarolina|Cleveland:USA:Ohio
Pittsburgh:USA:Pennsylvania|St. Louis:USA:Missouri|Kansas City:USA:Missouri|Sacramento:USA:California|Salt Lake City:USA:Utah
Indianapolis:USA:Indiana|Columbus:USA:Ohio|Milwaukee:USA:Wisconsin|Oklahoma City:USA:Oklahoma|Honolulu:USA:Hawaii|Anchorage:USA:Alaska
Washington DC:USA:DC|Washington D.C.:USA:DC|Oakland:USA:California|Tucson:USA:Arizona|Albuquerque:USA:NewMexico|Louisville:USA:Kentucky
Toronto:Canada:Ontario|Vancouver:Canada:BritishColumbia|Montreal:Canada:Quebec|Ottawa:Canada:Ontario|Calgary:Canada:Alberta|Edmonton:Canada:Alberta
Mexico City:Mexico:|Tijuana:Mexico:BajaCalifornia|Guadalajara:Mexico:Jalisco|Monterrey:Mexico:NuevoLeon|Cancun:Mexico:QuintanaRoo|Acapulco:Mexico:Guerrero
Havana:Cuba:|Port-au-Prince:Haiti:|Bogota:Colombia:|Medellin:Colombia:|Caracas:Venezuela:|Quito:Ecuador:|Lima:Peru:|Santiago:Chile:|Buenos Aires:Argentina:
Sao Paulo:Brazil:SaoPaulo|Rio de Janeiro:Brazil:RioDeJaneiro|Brasilia:Brazil:|La Paz:Bolivia:|Panama City:Panama:
London:UK:England|Manchester:UK:England|Birmingham:UK:England|Liverpool:UK:England|Glasgow:UK:Scotland|Edinburgh:UK:Scotland|Belfast:UK:NorthernIreland|Cardiff:UK:Wales
Dublin:Ireland:|Paris:France:|Marseille:France:|Lyon:France:|Berlin:Germany:|Munich:Germany:Bavaria|Hamburg:Germany:|Frankfurt:Germany:|Madrid:Spain:|Barcelona:Spain:Catalonia
Lisbon:Portugal:|Rome:Italy:|Milan:Italy:|Naples:Italy:|Athens:Greece:|Amsterdam:Netherlands:|Brussels:Belgium:|Zurich:Switzerland:|Geneva:Switzerland:|Vienna:Austria:
Copenhagen:Denmark:|Oslo:Norway:|Stockholm:Sweden:|Helsinki:Finland:|Reykjavik:Iceland:|Warsaw:Poland:|Prague:Czechia:|Budapest:Hungary:|Bucharest:Romania:|Sofia:Bulgaria:
Belgrade:Serbia:|Zagreb:Croatia:|Kyiv:Ukraine:|Kiev:Ukraine:|Kharkiv:Ukraine:|Odesa:Ukraine:|Zaporizhzhia:Ukraine:|Kherson:Ukraine:|Donetsk:Ukraine:|Moscow:Russia:|St. Petersburg:Russia:
Minsk:Belarus:|Istanbul:Turkey:|Ankara:Turkey:|Tbilisi:Georgia:|Jerusalem:Israel:|Tel Aviv:Israel:|Haifa:Israel:|Gaza City:Palestine:Gaza|Rafah:Palestine:Gaza|Khan Younis:Palestine:Gaza
Beirut:Lebanon:|Damascus:Syria:|Aleppo:Syria:|Baghdad:Iraq:|Tehran:Iran:|Isfahan:Iran:|Amman:Jordan:|Riyadh:SaudiArabia:|Jeddah:SaudiArabia:|Sanaa:Yemen:|Doha:Qatar:|Dubai:UAE:|Abu Dhabi:UAE:
Kuwait City:Kuwait:|Cairo:Egypt:|Alexandria:Egypt:|Tripoli:Libya:|Tunis:Tunisia:|Algiers:Algeria:|Casablanca:Morocco:|Khartoum:Sudan:|El Fasher:Sudan:Darfur|Addis Ababa:Ethiopia:
Mogadishu:Somalia:|Nairobi:Kenya:|Kampala:Uganda:|Kinshasa:DRC:|Goma:DRC:|Luanda:Angola:|Lagos:Nigeria:|Abuja:Nigeria:|Accra:Ghana:|Dakar:Senegal:|Johannesburg:SouthAfrica:|Cape Town:SouthAfrica:
Pretoria:SouthAfrica:|Harare:Zimbabwe:|Kabul:Afghanistan:|Kandahar:Afghanistan:|Islamabad:Pakistan:|Karachi:Pakistan:|Lahore:Pakistan:|Peshawar:Pakistan:|Delhi:India:|New Delhi:India:Delhi
Mumbai:India:Maharashtra|Kolkata:India:WestBengal|Chennai:India:TamilNadu|Bengaluru:India:Karnataka|Bangalore:India:Karnataka|Hyderabad:India:Telangana|Dhaka:Bangladesh:|Colombo:SriLanka:|Kathmandu:Nepal:
Yangon:Myanmar:|Bangkok:Thailand:|Hanoi:Vietnam:|Ho Chi Minh City:Vietnam:|Phnom Penh:Cambodia:|Kuala Lumpur:Malaysia:|Singapore:Singapore:|Jakarta:Indonesia:|Manila:Philippines:|Beijing:China:
Shanghai:China:|Shenzhen:China:Guangdong|Guangzhou:China:Guangdong|Chengdu:China:Sichuan|Wuhan:China:Hubei|Hong Kong:HongKong:|Taipei:Taiwan:|Tokyo:Japan:|Osaka:Japan:|Kyoto:Japan:
Seoul:SouthKorea:|Pyongyang:NorthKorea:|Ulaanbaatar:Mongolia:|Astana:Kazakhstan:|Tashkent:Uzbekistan:|Sydney:Australia:NewSouthWales|Melbourne:Australia:Victoria|Brisbane:Australia:Queensland
Perth:Australia:WesternAustralia|Canberra:Australia:|Auckland:NewZealand:|Wellington:NewZealand:|Christchurch:NewZealand:|Port Moresby:PapuaNewGuinea:
"""
_CITY = {}
for _ln in _CITY_SRC.strip().splitlines():
    for _it in _ln.split("|"):
        _nm, _c, _st = _it.split(":")
        _CITY[_nm.strip().lower()] = (pascal(_nm), _c, _st)
_CITY_RX = re.compile(r"(?<![A-Za-z])(" + "|".join(re.escape(n) for n in sorted(_CITY, key=len, reverse=True)) + r")(?![A-Za-z])", re.I)
_CTRY_RX = re.compile(r"(?<![A-Za-z.])(" + "|".join(re.escape(n) for n in sorted((a for a in _COUNTRY if a not in _TEXT_SKIP and len(a) > 3), key=len, reverse=True)) + r")(?![A-Za-z])", re.I)
_USSTATE_RX = re.compile(r"(?<![A-Za-z])(" + "|".join(sorted((re.escape(v) for v in {
    "Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado", "Connecticut", "Delaware", "Florida", "Hawaii", "Idaho", "Illinois",
    "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana", "Maine", "Maryland", "Massachusetts", "Michigan", "Minnesota", "Mississippi",
    "Missouri", "Montana", "Nebraska", "Nevada", "New Hampshire", "New Jersey", "New Mexico", "North Carolina", "North Dakota", "Ohio",
    "Oklahoma", "Oregon", "Pennsylvania", "Rhode Island", "South Carolina", "South Dakota", "Tennessee", "Texas", "Utah", "Vermont",
    "West Virginia", "Wisconsin", "Wyoming"}), key=len, reverse=True)) + r")(?![A-Za-z])")
_US_CITY_STATE = re.compile(r"\b([A-Z][a-z]+(?:[ -][A-Z][a-z]+)?),\s+(" + "|".join(sorted(_US_ABBR, key=len)) + r"|" + "|".join(
    re.escape(v) for v in ("Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado", "Connecticut", "Delaware", "Florida", "Georgia",
    "Hawaii", "Idaho", "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana", "Maryland", "Massachusetts", "Michigan",
    "Minnesota", "Mississippi", "Missouri", "Montana", "Nebraska", "Nevada", "Ohio", "Oklahoma", "Oregon", "Pennsylvania", "Tennessee",
    "Texas", "Utah", "Vermont", "Virginia", "Wisconsin", "Wyoming")) + r")\b")
_REGION_TAG = {"na": "NorthAmerica", "la": "LatinAmerica", "eu": "Europe", "me": "MiddleEast", "af": "Africa", "as": "Asia", "oc": "Oceania"}
_PLACE_PREFIX = re.compile(r"^(?:\d+\s*km\s+[NSEW]{1,3}\s+of|offshore|near|off the coast of|off|north of|south of|east of|west of)\s+", re.I)
_UK_NATIONS = {"england": "England", "scotland": "Scotland", "wales": "Wales", "northern ireland": "NorthernIreland"}
_NOLOC = {"", "not listed", "global", "worldwide", "unknown", "n/a", "none", "multiple", "various"}

def _country_of(part):
    return _COUNTRY.get(re.sub(r"\s+", " ", part.strip().lower()))

def _state_of(part):
    p = part.strip()
    if p.upper() in _US_ABBR and (p.isupper() or p.upper() == "DC") and len(p) == 2:
        return _US_ABBR[p.upper()]
    return _US_NAME.get(pascal(p).lower())

def _loc_from_label(label):
    """(city, region, country) tags from a stored place label like 'Tijuana, Baja California, Mexico'."""
    lab = re.sub(r"\s+", " ", str(label or "")).strip()
    if lab.lower() in _NOLOC:
        return None
    if re.match(r"^washington,?\s*(?:d\.?c\.?)(?:,?\s*(?:usa|us|united states))?$", lab, re.I):
        return ("WashingtonDC", "", "USA")
    parts = [_PLACE_PREFIX.sub("", p.strip()) for p in lab.split(",") if p.strip()]
    parts = [p for p in parts if not re.search(r"\d", p) and p.lower() not in _NOLOC]
    if not parts:
        return None
    country = state = ""
    rest = []
    for p in parts:
        if p.strip().lower() in _UK_NATIONS and len(parts) > 1:
            state = state or _UK_NATIONS[p.strip().lower()]; country = country or "UK"; continue
        c = _country_of(p)
        if c and not country and (p is parts[-1] or len(parts) == 1 or c in ("USA", "UK")):
            country = c; continue
        s = _state_of(p) if (len(parts) > 1 and (p is parts[-1] or p is parts[-2])) or len(parts) == 1 else None
        if s and not state and p is not parts[0]:
            state = s; continue
        rest.append(p)
    if state and not country:
        country = "USA"
    if len(parts) == 1 and not country and not state:
        low = parts[0].lower()
        if low in _CITY:
            nm, cc, st = _CITY[low]
            return (nm, st, cc)
        s = _state_of(parts[0])
        if s:
            return ("", s, "USA")
    city = pascal(rest[0]) if rest else ""
    region = state
    if not region and len(rest) >= 2:
        region = pascal(rest[1]) if len(rest) >= 2 else ""
    if city and not country and city.lower() in {pascal(n).lower() for n in _CITY}:
        nm, cc, st = _CITY[next(n for n in _CITY if pascal(n).lower() == city.lower())]
        country = cc
        region = region or st
    if city and city.lower() == region.lower():
        region = ""
    if region.endswith("Region") or len(region) > 24:
        region = ""
    return (city, region, country)

def _loc_from_text(text):
    m = _US_CITY_STATE.search(text)
    if m:
        st = _state_of(m.group(2)) or pascal(m.group(2))
        city = pascal(m.group(1))
        if city.lower() not in {x.lower() for x in _COUNTRY_TAGS} and city.lower() != st.lower():
            return (city, st, "USA")
    m = _CITY_RX.search(text)
    if m:
        nm, cc, st = _CITY[m.group(1).lower()]
        return (nm, st, cc)
    m = _USSTATE_RX.search(text)
    if m:
        return ("", _state_of(m.group(1)) or pascal(m.group(1)), "USA")
    m = _CTRY_RX.search(text)
    if m:
        return ("", "", _COUNTRY[m.group(1).lower()])
    return None

def location_tags(label="", text="", region_key=""):
    """City, full state/province, country, then any other places the story names (Matt t340u-t342u).

    Always scans the location label AND the title/body together, so a warning-zone label like
    "Northern El Paso County/... Below 7500 Ft, USA" still yields #Colorado #USA from the warned zone; the NWS office city is not tagged.
    Falls back to a region tag, then to #Global. Never #Listed. Capped at 5 so subject + SEO still fit.
    """
    try:
        import location_tags as LT
        core, extras = LT.core_and_extras(label, text, "")
        out = list(core) + list(extras)
    except Exception:
        got = _loc_from_label(label)
        if got and not any(got):
            got = None
        if got is None or not (got[0] or got[1] or got[2]):
            got = _loc_from_text(text)
        out = [t for t in (got or ()) if t]
        if not out and label and label.strip().lower() not in _NOLOC and len(label.split()) <= 4 and not re.search(r"\d", label):
            t = pascal(label)
            out = [t] if t else []
    rk = _REGION_TAG.get(region_key or "")
    if len(out) < 2 and rk and rk.lower() not in {o.lower() for o in out}:
        out.append(rk)
    if not out:
        out = ["Global"]
    seen, res = set(), []
    for t in out:
        if t.lower() in {"listed", "notlisted", "latest"}:
            continue
        if valid("#" + t) and t.lower() not in seen:
            seen.add(t.lower()); res.append(t)
    return res[:_CAPS["loc"]] or ["Global"]

# ----------------------------------------------------------------------------------------------------------- subject
# category key (wire_timeline.CATS) -> primary subject tags
_PRIMARY = {
    "quake": "Earthquake", "weather": "SevereWeather", "conflict": "Conflict", "politics": "Politics", "scandal": "Scandal",
    "unrest": "CivilUnrest", "crime": "Crime", "deaths": "Obituary", "people": "PublicFigures", "patents": "Patents",
    "disease": "Health", "wreck": "Crash", "infra": "Infrastructure", "hazard": "Emergency", "space": "SpaceWeather",
    "cyber": "Cybersecurity", "markets": "Markets", "uap": "UFO", "faith": "Religion", "other": "",
}
# (regex, tag): the first two distinct specifics are the secondary subject candidates (title first, then body)
_SPECIFIC = [(re.compile(p, re.I), t) for p, t in (
    (r"\bufos?\b|\bunidentified (?:flying|aerial|anomalous)|\bUAPs?\b|\bflying saucer", "UAP"), (r"\baliens?\b|\bextraterrestrial", "Extraterrestrial"),
    (r"\btsunami\b", "Tsunami"), (r"\bvolcan|\beruption\b", "Volcano"), (r"\baftershock", "Aftershock"), (r"\bearthquake|\bquake\b|\bseismic|^M\s?\d(?:\.\d)?\s+[-–—]|^M\s?\d\.\d", "Earthquake"),
    (r"\bwild ?fires?\b|\bbush ?fires?\b|\bforest fire", "Wildfire"), (r"\bhurricane", "Hurricane"), (r"\btyphoon|\bcyclone", "Typhoon"), (r"\btornado", "Tornado"),
    (r"\bflash flood", "FlashFlood"), (r"\bflood", "Flooding"), (r"\bblizzard|\bwinter storm|\bice storm|\bsnowstorm", "WinterStorm"),
    (r"\bheat ?wave|\bextreme heat", "Heatwave"), (r"\bdrought", "Drought"), (r"\blandslide|\bmudslide|\bavalanche", "Landslide"),
    (r"\bransomware", "Ransomware"), (r"\bdata (?:breach|leak)|\bbreach(?:ed|es)?\b.{0,40}\b(?:data|accounts?|records|passwords?|customers?|systems?|servers?|network)\b|\b(?:data|accounts?|records|systems?|servers?)\b.{0,40}\bbreach(?:ed|es)?\b|\bleak(?:ed)? data", "DataBreach"), (r"\bmalware|\bspyware|\btrojan", "Malware"),
    (r"\bzero[- ]day|\bCVE-\d{4}-\d+|\bvulnerabilit", "Vulnerability"), (r"\bphishing", "Phishing"), (r"\bcyber ?attack|\bhackers?\b|\bhacked\b", "Cyberattack"),
    (r"\bmass shooting|\bactive shooter", "ActiveShooter"), (r"\bshoot(?:ing|ings|out)?\b|\bgunfire|\bgunman", "Shooting"), (r"\bstabb", "Stabbing"),
    (r"\bhomicide|\bmurder", "Murder"), (r"\bkidnap|\babduct", "Kidnapping"), (r"\bhostage", "Hostages"), (r"\brobber|\bburglar|\bcarjack|\btheft\b", "Theft"),
    (r"\bfentanyl|\bdrug (?:bust|trafficking|cartel)|\bnarcotic|\boverdose", "Drugs"), (r"\bamber alert|\bmissing (?:child|girl|boy|person|woman|man)", "MissingPerson"),
    (r"\barrest|\bcharged\b|\bindict", "Arrest"), (r"\bmanhunt|\bfugitive", "Manhunt"), (r"\btrial\b|\bsentenc|\bverdict|\bconvicted", "Court"),
    (r"\bplane crash|\bairliner|\bairline|\bflight\b|\baircraft|\bairport|\bhelicopter|\bFAA\b|\bjet\b", "Aviation"), (r"\bderail|\btrain\b|\brailway", "Rail"),
    (r"\bshipwreck|\bcapsiz|\bferry\b|\bvessel|\bcargo ship|\btanker\b|\bmaritime", "Maritime"),
    (r"\bmissile", "Missiles"), (r"\bairstrike|\bair strike", "Airstrike"), (r"\bdrone", "Drones"), (r"\bceasefire|\btruce\b", "Ceasefire"),
    (r"\bnuclear", "Nuclear"), (r"\binvasion|\boffensive\b|\bfrontline|\bshelling|\bwar\b", "War"), (r"\bterror", "Terrorism"), (r"\bsanction", "Sanctions"),
    (r"\belection|\bballot|\bvoters?\b|\bcampaign\b|\bprimary\b", "Election"), (r"\btariff", "Tariffs"), (r"\bimmigra|\bdeport|\bborder patrol|\basylum", "Immigration"),
    (r"\bimpeach|\bcongress|\bsenate\b|\bparliament|\blegislat", "Legislation"), (r"\bsupreme court|\bjudge\b|\bruling\b", "Courts"),
    (r"\bprotest|\bdemonstrat|\briot", "Protests"), (r"\bstrike(?:s|rs)?\b.{0,20}\b(?:workers|union)|\bwalkout", "LaborStrike"),
    (r"\boutbreak|\bepidemic|\bpandemic", "Outbreak"), (r"\bmeasles", "Measles"), (r"\bbird flu|\bH5N1|\bavian", "BirdFlu"), (r"\bcholera|\bebola|\bmarburg|\bmpox|\bdengue|\bmalaria", "Epidemic"),
    (r"\brecall\b", "Recall"), (r"\bevacuat", "Evacuation"), (r"\bexplosion|\bexplode|\bblast\b", "Explosion"), (r"\b(?:house|home|apartment|building|warehouse|factory) fire|\bfire\b", "Fire"),
    (r"\bpower (?:outage|cut)|\bblackout\b|\bgrid (?:failure|down)", "PowerOutage"), (r"\bgas leak|\bchemical spill|\btoxic", "HazMat"),
    (r"\bsolar flare|\bgeomagnetic|\bsolar storm|\bcoronal", "SolarStorm"), (r"\bsatellite|\brocket launch|\blaunch(?:ed)? (?:a )?rocket|\bspace station", "Space"),
    (r"\bstocks?\b|\bshares\b|\bDow\b|\bNasdaq|\bS&P", "Stocks"), (r"\binflation|\binterest rates?\b|\bCPI\b|\bGDP\b|\brecession|\bjobs report|\bunemployment", "Economy"),
    (r"\bbitcoin|\bcrypto", "Crypto"), (r"\bbank(?:ing|s)?\b.{0,12}(?:fail|collapse)|\bbankrupt", "Bankruptcy"), (r"\boil\b|\bcrude\b|\bgasoline|\bOPEC", "Oil"),
    (r"\bAI\b|\bartificial intelligence|\bchatbot|\bLLM\b|\bmachine learning", "AI"), (r"\bchips?\b|\bsemiconductor|\bsmartphone|\bsoftware|\bstartup", "Tech"),
    (r"\bpatent", "Patents"), (r"\bobituar|\bdies at\b|\bpassed away", "Obituary"),
)]
_SPEC_PRIMARY_FOR_OTHER = {"Aviation": "Aviation", "Economy": "Economy", "Stocks": "Markets", "Crypto": "Crypto", "AI": "TechNews", "Tech": "TechNews",
                           "Oil": "Energy", "Election": "Politics", "Tariffs": "Economy", "Immigration": "Immigration", "Sanctions": "Geopolitics",
                           "Legislation": "Politics", "Courts": "Law", "Recall": "ConsumerAlert"}

# related reach tags, by subject (these lead the viral slot)
_SEO_BY_SUBJECT = {
    "Earthquake": ["EarthquakeAlert", "Seismic", "DisasterAlert"], "SevereWeather": ["WeatherAlert", "Weather", "StormWatch"],
    "Conflict": ["WorldNews", "Geopolitics", "NationalSecurity"], "War": ["WorldNews", "Geopolitics", "NationalSecurity"],
    "Politics": ["PoliticalNews", "Government", "Policy"], "Crime": ["CrimeNews", "PublicSafety", "Police"],
    "Cybersecurity": ["InfoSec", "TechNews", "DataSecurity"], "Cyberattack": ["InfoSec", "CyberSecurity", "TechNews"],
    "Ransomware": ["InfoSec", "CyberSecurity", "TechNews"], "DataBreach": ["InfoSec", "Privacy", "TechNews"],
    "Health": ["PublicHealth", "HealthAlert", "HealthNews"], "Outbreak": ["PublicHealth", "HealthAlert", "Disease"],
    "Markets": ["MarketAlert", "Finance", "Investing"], "Economy": ["MarketAlert", "Finance", "EconomyNews"], "Stocks": ["MarketAlert", "WallStreet", "Investing"],
    "UFO": ["Alien", "Extraterrestrial", "Disclosure"], "UAP": ["Alien", "Extraterrestrial", "Disclosure"],
    "Crash": ["TrafficAlert", "PublicSafety", "BreakingNews"], "Aviation": ["AviationNews", "FlightSafety", "TravelAlert"],
    "Emergency": ["EmergencyAlert", "PublicSafety", "Safety"], "Infrastructure": ["PublicSafety", "Utilities", "Alert"],
    "PowerOutage": ["PublicSafety", "Utilities", "Alert"], "SpaceWeather": ["SolarStorm", "Space", "Science"], "Space": ["Science", "SpaceNews", "Innovation"],
    "CivilUnrest": ["Protests", "WorldNews", "PublicSafety"], "Protests": ["Protests", "WorldNews", "PublicSafety"],
    "Scandal": ["Investigation", "PoliticalNews", "Accountability"], "Patents": ["Innovation", "TechNews", "Business"], "TechNews": ["Innovation", "TechNews", "Business"],
    "AI": ["ArtificialIntelligence", "TechNews", "Innovation"], "Tech": ["TechNews", "Innovation", "Business"],
    "Obituary": ["RIP", "Tribute", "Remembering"], "Religion": ["Faith", "WorldNews", "Community"], "PublicFigures": ["PoliticalNews", "WorldNews", "InTheNews"],
    "Energy": ["EnergyNews", "MarketAlert", "Oil"], "Law": ["LegalNews", "Justice", "Courts"], "Immigration": ["PoliticalNews", "Policy", "Border"],
    "Geopolitics": ["WorldNews", "NationalSecurity", "Diplomacy"], "ConsumerAlert": ["ConsumerAlert", "Safety", "Recall"],
}
_SEO_GENERIC = ["BreakingNews", "Developing", "Alert", "WorldNews", "NewsAlert", "Trending", "Update"]
_SEO_BY_CAT = {
    "quake": ["BreakingNews", "Developing", "Emergency", "Alert"], "weather": ["BreakingNews", "Developing", "Emergency", "Alert"],
    "conflict": ["BreakingNews", "Developing", "Defense", "Alert"], "politics": ["BreakingNews", "Developing", "Government", "Alert"],
    "crime": ["BreakingNews", "Developing", "Alert", "Safety"], "cyber": ["BreakingNews", "Developing", "Privacy", "Alert"],
    "markets": ["BreakingNews", "Developing", "Business", "Alert"], "uap": ["BreakingNews", "Developing", "Mystery", "Alert"],
    "disease": ["BreakingNews", "Developing", "Health", "Alert"],
}

def subject_tags(cat, title, body=""):
    """1-2 subject tags: the category beat first, then the most specific keyword in the story."""
    cat = (cat or "other").lower()
    text = (title or "") + " " + (body or "")
    specs = []
    for src in (title or "", text):
        for rx, tg in _SPECIFIC:
            if tg not in specs and rx.search(src):
                specs.append(tg)
    if cat == "wreck" and not any(s in specs for s in ("Aviation", "Rail", "Maritime", "Crash")):
        pass
    prim = _PRIMARY.get(cat, "")
    if cat == "cyber":
        prim = "Cyberattack" if any(s in specs for s in ("Cyberattack", "Ransomware", "DataBreach", "Malware", "Phishing")) else "Cybersecurity"
    if cat == "uap":
        prim = "UFO"; specs = [s for s in specs if s != "UFO"]
        if "UAP" not in specs: specs.insert(0, "UAP")
    if cat == "weather" and any(s in specs for s in ("Wildfire",)):
        prim = "Wildfire"
    if cat == "quake" and "Volcano" in specs and "Earthquake" not in specs[:1]:
        prim = "Volcano"
    if not prim:
        for s in specs:
            if s in _SPEC_PRIMARY_FOR_OTHER:
                prim = _SPEC_PRIMARY_FOR_OTHER[s]; break
        if not prim and specs:
            prim = specs[0]
    if not prim:
        prim = "WorldAffairs"
    sec = [s for s in specs if s != prim and s.lower() != prim.lower()]
    # a secondary that only repeats the beat adds nothing
    if prim == "Earthquake": sec = [s for s in sec if s != "Earthquake"]
    out = [prim] + sec[:1]
    seen, res = set(), []
    for t in out:
        if t.lower() not in seen:
            seen.add(t.lower()); res.append(t)
    if cat == "uap" and "UAP" not in res and len(res) < 2:
        res.append("UAP")
    return res[:_CAPS["subj"]]

# ----------------------------------------------------------------------------------------------------------- people
# alias (case-sensitive, whole word) -> tag. Surnames only when they are unambiguous in the news.
_PEOPLE_SRC = """
DonaldTrump: Donald Trump|Donald J. Trump|President Trump|Trump
MelaniaTrump: Melania Trump|First Lady Melania
JDVance: JD Vance|J.D. Vance|Vance
JoeBiden: Joe Biden|Biden
KamalaHarris: Kamala Harris|Harris Campaign
BarackObama: Barack Obama|Obama
HillaryClinton: Hillary Clinton
MarcoRubio: Marco Rubio|Rubio
PeteHegseth: Pete Hegseth|Hegseth
PamBondi: Pam Bondi|Bondi
KashPatel: Kash Patel
KristiNoem: Kristi Noem|Noem
ScottBessent: Scott Bessent|Bessent
HowardLutnick: Howard Lutnick|Lutnick
TulsiGabbard: Tulsi Gabbard|Gabbard
RFKJr: Robert F. Kennedy Jr.|Robert F. Kennedy Jr|RFK Jr.|RFK Jr
KarolineLeavitt: Karoline Leavitt|Leavitt
JeromePowell: Jerome Powell|Powell
GavinNewsom: Gavin Newsom|Newsom
RonDeSantis: Ron DeSantis|DeSantis
GregAbbott: Greg Abbott
KathyHochul: Kathy Hochul|Hochul
ZohranMamdani: Zohran Mamdani|Mamdani
EricAdams: Eric Adams
KarenBass: Karen Bass
BrandonJohnson: Brandon Johnson
ChuckSchumer: Chuck Schumer|Schumer
HakeemJeffries: Hakeem Jeffries|Jeffries
MikeJohnson: Mike Johnson|Speaker Johnson
JohnThune: John Thune|Thune
NancyPelosi: Nancy Pelosi|Pelosi
BernieSanders: Bernie Sanders
AOC: Alexandria Ocasio-Cortez|Ocasio-Cortez|AOC
TedCruz: Ted Cruz
ElonMusk: Elon Musk|Musk
JeffBezos: Jeff Bezos|Bezos
MarkZuckerberg: Mark Zuckerberg|Zuckerberg
SamAltman: Sam Altman|Altman
SatyaNadella: Satya Nadella|Nadella
SundarPichai: Sundar Pichai|Pichai
TimCook: Tim Cook
JensenHuang: Jensen Huang
BillGates: Bill Gates
WarrenBuffett: Warren Buffett|Buffett
DarioAmodei: Dario Amodei
DemisHassabis: Demis Hassabis
PeterThiel: Peter Thiel
LarryEllison: Larry Ellison
TaylorSwift: Taylor Swift
Beyonce: Beyonce|Beyoncé
KimKardashian: Kim Kardashian
KanyeWest: Kanye West|Ye
DrakeOfficial: Drake
TravisKelce: Travis Kelce
LeBronJames: LeBron James|LeBron
PatrickMahomes: Patrick Mahomes|Mahomes
LionelMessi: Lionel Messi|Messi
CristianoRonaldo: Cristiano Ronaldo|Ronaldo
VladimirPutin: Vladimir Putin|Putin
SergeyLavrov: Sergey Lavrov|Sergei Lavrov|Lavrov
DmitryPeskov: Dmitry Peskov|Peskov
VolodymyrZelensky: Volodymyr Zelensky|Volodymyr Zelenskyy|Zelensky|Zelenskyy|Zelenskiy
XiJinping: Xi Jinping|President Xi
WangYi: Wang Yi
NarendraModi: Narendra Modi|Modi
EmmanuelMacron: Emmanuel Macron|Macron
KeirStarmer: Keir Starmer|Starmer
FriedrichMerz: Friedrich Merz|Merz
OlafScholz: Olaf Scholz|Scholz
GiorgiaMeloni: Giorgia Meloni|Meloni
PedroSanchez: Pedro Sanchez|Pedro Sánchez
UrsulaVonDerLeyen: Ursula von der Leyen|von der Leyen
MarkRutte: Mark Rutte|Rutte
AntonioGuterres: Antonio Guterres|António Guterres|Guterres
PopeLeoXIV: Pope Leo XIV|Pope Leo
PopeFrancis: Pope Francis
BenjaminNetanyahu: Benjamin Netanyahu|Netanyahu|Bibi Netanyahu
IsraelKatz: Israel Katz
MahmoudAbbas: Mahmoud Abbas
RecepTayyipErdogan: Recep Tayyip Erdogan|Recep Tayyip Erdoğan|Erdogan|Erdoğan
AliKhamenei: Ali Khamenei
MojtabaKhamenei: Mojtaba Khamenei|Khamenei
MasoudPezeshkian: Masoud Pezeshkian|Pezeshkian
AbbasAraghchi: Abbas Araghchi|Araghchi
MohammedBinSalman: Mohammed bin Salman|Mohammad bin Salman|MBS
KimJongUn: Kim Jong Un|Kim Jong-un
LeeJaeMyung: Lee Jae-myung|Lee Jae Myung
ShigeruIshiba: Shigeru Ishiba|Ishiba
SanaeTakaichi: Sanae Takaichi|Takaichi
MarkCarney: Mark Carney|Carney
JustinTrudeau: Justin Trudeau|Trudeau
ClaudiaSheinbaum: Claudia Sheinbaum|Sheinbaum
LulaDaSilva: Lula da Silva|Luiz Inacio Lula da Silva|Lula
JairBolsonaro: Jair Bolsonaro|Bolsonaro
JavierMilei: Javier Milei|Milei
NicolasMaduro: Nicolas Maduro|Nicolás Maduro|Maduro
NayibBukele: Nayib Bukele|Bukele
AnthonyAlbanese: Anthony Albanese|Albanese
ChristopherLuxon: Christopher Luxon|Luxon
CyrilRamaphosa: Cyril Ramaphosa|Ramaphosa
BolaTinubu: Bola Tinubu|Tinubu
AbiyAhmed: Abiy Ahmed
AbdelFattahElSisi: Abdel Fattah el-Sisi|el-Sisi|Sisi
ViktorOrban: Viktor Orban|Viktor Orbán|Orban|Orbán
RobertFico: Robert Fico
GeertWilders: Geert Wilders
MarineLePen: Marine Le Pen|Le Pen
NigelFarage: Nigel Farage|Farage
KingCharles: King Charles III|King Charles
PrinceWilliam: Prince William
PrinceHarry: Prince Harry
MeghanMarkle: Meghan Markle
JeffreyEpstein: Jeffrey Epstein|Epstein
GhislaineMaxwell: Ghislaine Maxwell
LuigiMangione: Luigi Mangione|Mangione
DiddySeanCombs: Sean Combs|Diddy
IlhamAliyev: Ilham Aliyev|Aliyev|Aliev
ShavkatMirziyoyev: Shavkat Mirziyoyev|Mirziyoyev
KassymJomartTokayev: Kassym-Jomart Tokayev|Tokayev
JohannWadephul: Johann Wadephul|Wadephul
DonaldTusk: Donald Tusk
KajaKallas: Kaja Kallas|Kallas
AntonioCosta: Antonio Costa|António Costa
AlexanderStubb: Alexander Stubb|Stubb
MetteFrederiksen: Mette Frederiksen
AleksandarVucic: Aleksandar Vucic|Aleksandar Vučić|Vucic
AndyBurnham: Andy Burnham|Burnham
RachelReeves: Rachel Reeves
WesStreeting: Wes Streeting
KemiBadenoch: Kemi Badenoch|Badenoch
BorisJohnson: Boris Johnson
ChristineLagarde: Christine Lagarde|Lagarde
KristalinaGeorgieva: Kristalina Georgieva
LaiChingTe: Lai Ching-te
PrabowoSubianto: Prabowo Subianto|Prabowo
FerdinandMarcos: Ferdinand Marcos Jr.|Bongbong Marcos|Marcos Jr.
MuhammadYunus: Muhammad Yunus
ShehbazSharif: Shehbaz Sharif
ImranKhan: Imran Khan
AsimMunir: Asim Munir
SteveWitkoff: Steve Witkoff|Witkoff
StephenMiller: Stephen Miller
TomHoman: Tom Homan|Homan
MikeWaltz: Mike Waltz
LindseyGraham: Lindsey Graham
MarjorieTaylorGreene: Marjorie Taylor Greene
JoshShapiro: Josh Shapiro
JBPritzker: JB Pritzker|J.B. Pritzker|Pritzker
GretchenWhitmer: Gretchen Whitmer|Whitmer
AndyBeshear: Andy Beshear
KatieBritt: Katie Britt
RandPaul: Rand Paul
MattGaetz: Matt Gaetz
JackSmith: Jack Smith
LetitiaJames: Letitia James
JamesComey: James Comey|Comey
CharlieKirk: Charlie Kirk
JoeRogan: Joe Rogan
TuckerCarlson: Tucker Carlson
"""
_PEOPLE = {}
for _ln in _PEOPLE_SRC.strip().splitlines():
    _tag, _al = _ln.split(":", 1)
    for _a in _al.strip().split("|"):
        _PEOPLE[_a.strip()] = _tag.strip()
_PEOPLE_RX = re.compile(r"(?<![A-Za-z0-9@#])(" + "|".join(re.escape(a) for a in sorted(_PEOPLE, key=len, reverse=True)) + r")(?![A-Za-z0-9])")
_PEOPLE_NEEDS_CTX = {"Powell": r"\b(?:Jerome Powell|Fed Chair\w* Powell|Powell said the Fed)", "Drake": r"\b(?:rapper Drake|Drake (?:released|dropped|announced|concert|album))",
                     "Ye": r"\b(?:rapper Ye|Kanye|Ye (?:released|announced|album|concert))", "Vance": r"\b(?:Vice President (?:JD )?Vance|Vance said)",
                     "Leavitt": r"\b(?:Press Secretary (?:Karoline )?Leavitt|Leavitt said)", "Bondi": r"\b(?:Attorney General (?:Pam )?Bondi|Bondi said)"}

_HONOR = r"(?:President|Vice President|Prime Minister|Chancellor|Premier|Foreign Minister|Defense Minister|Defence Minister|Finance Minister|Minister|Secretary|Sec\.|Sen\.|Senator|Rep\.|Representative|Congressman|Congresswoman|Gov\.|Governor|Mayor|Judge|Justice|Sheriff|Chief|CEO|Chairman|Chairwoman|Gen\.|General|Adm\.|Admiral|Dr\.|Pope|King|Queen|Prince|Princess|Ambassador|Commissioner|Director|Speaker|Attorney General|Coach)"
_NAME = r"([A-Z][a-z]{1,15}(?:[-'][A-Z]?[a-z]{1,12})?(?:\s+[A-Z]\.)?\s+(?:(?:van|von|de|del|da|al|el|bin|ibn|Mc|Mac)\s+)?[A-Z][a-zA-Z'’-]{2,17})"
_HONOR_RX = re.compile(r"\b" + _HONOR + r"\s+" + _NAME + r"\b")
_SAID_VERBS = r"(?:said|says|told|announced|confirmed|warned|stated|tweeted|posted|wrote|added|insisted|claimed|denied|urged|vowed|called|ordered|signed|met|visited|slammed|blasted|praised|criticized|threatened|declared|revealed|suggested|argued|pledged|promised|resigned|endorsed|unveiled)"
_SAID_RX = re.compile(r"\b" + _NAME + r",?\s+" + _SAID_VERBS + r"\b")
_GIVEN = set("""james john robert michael william david richard joseph thomas charles christopher daniel matthew anthony mark donald steven paul andrew joshua kenneth kevin brian george timothy ronald edward jason jeffrey ryan jacob gary nicholas eric jonathan stephen larry justin scott brandon benjamin samuel gregory alexander patrick frank raymond jack dennis jerry tyler aaron jose adam nathan henry zachary douglas peter kyle noah ethan jeremy walter christian keith roger terry austin sean gerald carl harold dylan arthur lawrence jordan jesse bryan billy bruce gabriel joe logan alan juan albert willie elijah wayne randy vincent philip eugene russell bobby harry johnny howard martin
mary patricia jennifer linda elizabeth barbara susan jessica sarah karen nancy lisa betty margaret sandra ashley kimberly emily donna michelle carol amanda dorothy melissa deborah stephanie rebecca sharon laura cynthia kathleen amy angela shirley anna brenda pamela emma nicole helen samantha katherine christine debra rachel carolyn janet catherine maria heather diane ruth julie olivia joyce virginia victoria kelly lauren christina joan evelyn judith megan cheryl andrea hannah jacqueline martha gloria teresa ann sara madison frances kathryn janice jean abigail alice julia judy sophia grace denise amber doris marilyn danielle beverly isabella theresa diana natalie brittany charlotte marie kayla alexis lori
vladimir volodymyr sergey sergei dmitry ivan alexei xi narendra emmanuel keir friedrich olaf giorgia pedro ursula antonio recep mohammed mohammad ali hassan hussein omar ahmed abdel abdul mahmoud benjamin netanyahu yoav kim jae shinzo fumio shigeru luiz javier nicolas claudia gustavo cyril bola hakeem chuck mitch kamala barack hillary tulsi pete kash pam kristi marco scott howard jerome gavin ron greg kathy zohran bernie ted elon jeff sundar satya jensen tim dario demis peter taylor kanye travis lebron lionel cristiano justin marine nigel geert viktor""".split())
_NONPERSON = set("""january february march april may june july august september october november december monday tuesday wednesday thursday friday saturday sunday
police department office council ministry health authority university hospital county city state bank group company corporation committee commission agency service services
airlines airways news times post press daily herald tribune journal network television radio media report reports officials official spokesman spokesperson statement
white house new york los angeles san francisco las vegas new orleans united states north south east west central river lake mountain island islands
black friday cyber monday world cup super bowl christmas easter thanksgiving halloween
manager director chairman chairwoman governor commissioner officer secretary minister president chief general senior deputy assistant executive spokesman
captain sergeant detective inspector superintendent attorney lawyer prosecutor investigator analyst expert former acting interim""".split())
_PLACE_WORDS = {w.lower() for w in _COUNTRY} | {k for k in _CITY} | {s.lower() for s in _US_NAME}

def _person_ok(name, honorific=False):
    toks = [t for t in re.split(r"[\s]+", name.strip()) if t]
    if len(toks) < 2 or len(toks) > 4:
        return False
    low = [re.sub(r"[^a-z]", "", t.lower()) for t in toks]
    if any(t in _NONPERSON for t in low) or " ".join(low) in _PLACE_WORDS or name.lower() in _PLACE_WORDS:
        return False
    if not honorific and low[0] not in _GIVEN:
        return False
    return True

def person_tags(text):
    out, seen = [], set()
    def add(t):
        if t and valid("#" + t) and t.lower() not in seen:
            seen.add(t.lower()); out.append(t)
    cand = []
    for m in _PEOPLE_RX.finditer(text):
        alias = m.group(1)
        need = _PEOPLE_NEEDS_CTX.get(alias)
        if need and not re.search(need, text):
            continue
        cand.append((m.start(), _PEOPLE[alias]))
    for rx, hon in ((_HONOR_RX, True), (_SAID_RX, False)):
        for m in rx.finditer(text):
            nm = m.group(1)
            if _person_ok(nm, hon):
                full = pascal(re.sub(r"\b([A-Z])\.", r"\1", nm))
                if full and len(full) <= 26:
                    cand.append((m.start(), _PEOPLE.get(nm) or full))
    for _pos, t in sorted(cand, key=lambda x: x[0]):
        add(t)
    return out[:_CAPS["ppl"]]

# ----------------------------------------------------------------------------------------------------------- companies / organizations
_ORG_SRC = """
OpenAI: OpenAI
Anthropic: Anthropic
Google: Google|Alphabet
Apple: Apple Inc|iPhone|iPad
Microsoft: Microsoft
Amazon: Amazon|AWS
Meta: Meta Platforms|Facebook|Instagram|WhatsApp
Tesla: Tesla
SpaceX: SpaceX|Starship|Starlink
Nvidia: Nvidia|NVIDIA
Intel: Intel Corp
AMD: AMD
TSMC: TSMC
Samsung: Samsung
Huawei: Huawei
TikTok: TikTok|ByteDance
Netflix: Netflix
Uber: Uber
Boeing: Boeing
Airbus: Airbus
Walmart: Walmart
Disney: Disney
Oracle: Oracle
IBM: IBM
Cisco: Cisco
Palantir: Palantir
CrowdStrike: CrowdStrike
Cloudflare: Cloudflare
Coinbase: Coinbase
Binance: Binance
JPMorgan: JPMorgan|JP Morgan
GoldmanSachs: Goldman Sachs
MorganStanley: Morgan Stanley
BankOfAmerica: Bank of America
WellsFargo: Wells Fargo
Citigroup: Citigroup|Citibank
BlackRock: BlackRock
ExxonMobil: Exxon|ExxonMobil
Chevron: Chevron
Aramco: Aramco
Pfizer: Pfizer
Moderna: Moderna
Toyota: Toyota
Volkswagen: Volkswagen
Nissan: Nissan
Honda: Honda
Hyundai: Hyundai
Lockheed: Lockheed Martin|Lockheed
RTX: RTX|Raytheon
Northrop: Northrop Grumman
UnitedAirlines: United Airlines
AmericanAirlines: American Airlines
DeltaAirLines: Delta Air Lines|Delta Airlines
SouthwestAirlines: Southwest Airlines
Ryanair: Ryanair
Emirates: Emirates Airline
NASA: NASA
ESA: ESA|European Space Agency
Pentagon: Pentagon|Department of Defense|Department of War|DoD
WhiteHouse: White House
Kremlin: Kremlin
NATO: NATO
UN: United Nations|UN Security Council|UN
EU: European Union|European Commission|EU
WHO: World Health Organization
IMF: IMF|International Monetary Fund
WorldBank: World Bank
OPEC: OPEC
FBI: FBI|Federal Bureau of Investigation
CIA: CIA
NSA: NSA
DHS: DHS|Department of Homeland Security
DOJ: DOJ|Justice Department|Department of Justice
ICE: ICE
CBP: CBP|Customs and Border Protection
FEMA: FEMA
NOAA: NOAA
NWS: NWS|National Weather Service
USGS: USGS
CDC: CDC
FDA: FDA
FAA: FAA
NTSB: NTSB
SEC: SEC|Securities and Exchange Commission
FederalReserve: Federal Reserve|the Fed
Treasury: Treasury Department|U.S. Treasury|US Treasury
Congress: Congress
Senate: Senate
SupremeCourt: Supreme Court
CISA: CISA
EPA: EPA
IRS: IRS
TSA: TSA
NYPD: NYPD
LAPD: LAPD
IDF: IDF|Israel Defense Forces
Hamas: Hamas
Hezbollah: Hezbollah
Houthis: Houthis|Houthi
ISIS: ISIS|Islamic State
Taliban: Taliban
Wagner: Wagner Group
IRGC: IRGC|Revolutionary Guard
Interpol: Interpol|INTERPOL
Europol: Europol
RedCross: Red Cross|Red Crescent
UNICEF: UNICEF
Greenpeace: Greenpeace
MSF: Doctors Without Borders|MSF
FIFA: FIFA
NFL: NFL
NBA: NBA
MLB: MLB
NHL: NHL
UFC: UFC
OlympicGames: IOC|International Olympic Committee
"""
_ORG = {}
for _ln in _ORG_SRC.strip().splitlines():
    _tag, _al = _ln.split(":", 1)
    for _a in _al.strip().split("|"):
        _ORG[_a.strip()] = _tag.strip()
_ORG_PLAIN = dict(_ORG)
# ambiguous words that name a company only in a company context
_ORG_RXS = [(re.compile(a), t) for a, t in (
    (r"\bApple(?:'s)?\s+(?:said|announced|unveiled|released|stock|shares|CEO|iOS|Watch|Vision|Store|App Store)\b|\b(?:at|from|by|of) Apple\b", "Apple"),
    (r"\bMeta(?:'s)?\s+(?:said|announced|AI|CEO|Platforms|shares|stock)\b", "Meta"),
    (r"\bIntel(?:'s)?\s+(?:said|announced|chips?|CEO|shares|stock)\b", "Intel"),
    (r"\bAmazon(?:'s)? (?:warehouse|Prime|Web Services|driver|workers)\b", "Amazon"),
)]
_ORG_RX = re.compile(r"(?<![A-Za-z0-9@#])(" + "|".join(re.escape(a) for a in sorted(_ORG_PLAIN, key=len, reverse=True)) + r")(?![A-Za-z0-9])")
_ORG_SUFFIX = re.compile(r"\b((?:[A-Z][A-Za-z&]{1,14})(?:\s+[A-Z][A-Za-z&]{1,14}){0,2})\s+(Inc\.?|Corp\.?|Corporation|Ltd\.?|LLC|PLC|LLP|LP|GmbH|Holdings|Technologies|Airlines|Airways|Motors|Pharmaceuticals|Therapeutics|Systems|Industries|Energy|Bank)\b")
_ORG_KEEP_SUFFIX = {"Airlines", "Airways", "Bank", "Motors"}
_ORG_BAD_FIRST = {"The", "A", "An", "This", "That", "New", "Federal", "National", "State", "United", "Central", "First", "Reuters", "Associated", "Bloomberg", "Fox", "NBC", "CBS", "ABC", "CNN", "BBC"}
# news outlets are sources, never companies the story is about
_OUTLETS = {"reuters", "ap", "associated press", "bbc", "cnn", "fox news", "nbc", "cbs", "abc news", "bloomberg", "npr", "politico", "axios", "daily mail", "new york times", "washington post"}

def org_tags(text, skip=()):
    out, seen = [], {s.lower() for s in skip}
    def add(t):
        if t and valid("#" + t) and t.lower() not in seen and t.lower() not in _OUTLETS:
            seen.add(t.lower()); out.append(t)
    cand = []
    for m in _ORG_RX.finditer(text):
        cand.append((m.start(), _ORG_PLAIN[m.group(1)]))
    for rx, t in _ORG_RXS:
        m = rx.search(text)
        if m:
            cand.append((m.start(), t))
    for m in _ORG_SUFFIX.finditer(text):
        first = m.group(1).split()[0]
        if first in _ORG_BAD_FIRST or m.group(1).split()[-1].lower() in _NONPERSON:
            continue
        name = m.group(1) + ((" " + m.group(2).rstrip(".")) if m.group(2).rstrip(".") in _ORG_KEEP_SUFFIX else "")
        t = pascal(name)
        if 3 <= len(t) <= 24:
            cand.append((m.start(), t))
    for _pos, t in sorted(cand, key=lambda x: x[0]):
        add(t)
    return out[:_CAPS["org"]]

# ----------------------------------------------------------------------------------------------------------- build
_BAN = {"truecrime", "clickbait", "gossip", "viral", "shocking", "blackoutnetwork"}

def _seo(cat, subjects, have, need, seed):
    """`need` high-reach topic tags: subject-related first, then the beat's own, then the global set (rotated by a stable hash)."""
    pool = []
    for s in subjects:
        pool.extend(_SEO_BY_SUBJECT.get(s, []))
    pool.extend(_SEO_BY_CAT.get((cat or "other").lower(), ["BreakingNews", "Developing", "Alert"]))
    g = list(_SEO_GENERIC)
    k = seed % len(g)
    pool.extend(g[k:] + g[:k])
    out, seen = [], {h.lower() for h in have}
    for t in pool:
        if t.lower() in seen or t.lower() in _BAN:
            continue
        seen.add(t.lower()); out.append(t)
        if len(out) >= need:
            break
    return out

def build(title, summary="", cat="", loc="", region_key="", extra=""):
    """The tags for one story, as ['#Tag', ...]: location, subject, people, companies, viral SEO. 5 to 7, never fewer than 5."""
    title = re.sub(r"https?://\S+", " ", str(title or ""))
    body = re.sub(r"^WHAT:\s*", "", re.sub(r"https?://\S+", " ", str(summary or "")))[:700]
    text = (title + ". " + body + " " + str(extra or ""))
    locs = location_tags(loc, title + " " + body[:300], region_key)
    subj = subject_tags(cat, title, body)
    skip = {x.lower() for x in locs + subj}
    ppl = [p for p in person_tags(text) if p.lower() not in skip]
    skip |= {p.lower() for p in ppl}
    orgs = [o for o in org_tags(text, skip)]
    # City / state / country first, then subject / people / orgs, then additional discussed places (they yield if the 7-tag budget is tight)
    try:
        import location_tags as LT
        core, _extras = LT.core_and_extras(loc, title + " " + body[:300], "")
        core_l = {t.lower() for t in core}
        loc_core = [t for t in locs if t.lower() in core_l]
        loc_extra = [t for t in locs if t.lower() not in {x.lower() for x in loc_core}]
        hl = {t.lower() for t in LT.demonym_tags(LT.strip_origin(title))}      # a country the HEADLINE names by demonym ("Mexicans" -> #Mexico) outranks subject tags
        loc_core += [t for t in loc_extra if t.lower() in hl]
        loc_extra = [t for t in loc_extra if t.lower() not in hl]
        if len(loc_core) < 2:
            # a region fallback (#MiddleEast) belongs in the location block, not after the subject
            loc_core, loc_extra = list(locs), []
    except Exception:
        loc_core, loc_extra = list(locs), []
    base = loc_core + subj + ppl + orgs + loc_extra
    seen, uniq = set(), []
    for t in base:
        if t.lower() not in seen and valid("#" + t):
            seen.add(t.lower()); uniq.append(t)
    uniq = uniq[:MAX_TAGS - 1]                       # one slot is always kept for the viral SEO tag
    seed = zlib.crc32((title or "").encode("utf-8", "ignore"))
    need = max(1, MIN_TAGS + 1 - len(uniq))          # aim for 6 tags overall
    tags = uniq + _seo(cat, subj, uniq, need, seed)
    if len(tags) < MIN_TAGS:                         # cannot happen with the pools above; kept as a hard floor
        for t in _SEO_GENERIC + ["News", "Headlines", "Today", "Updates"]:
            if t.lower() not in {x.lower() for x in tags}:
                tags.append(t)
            if len(tags) >= MIN_TAGS:
                break
    return ["#" + t for t in tags[:MAX_TAGS]]

# ----------------------------------------------------------------------------------------------------------- attach to Wire items
_MEMO = {}
_MEMO_MAX = 6000

def tags_for_item(it):
    key = (it.get("h"), it.get("loc"), it.get("k"), (it.get("d") or it.get("s") or "")[:300], it.get("g"))
    got = _MEMO.get(key)
    if got is None:
        got = build(it.get("h") or "", (it.get("d") or "") or (it.get("s") or ""), it.get("k") or "", it.get("loc") or "", it.get("g") or "")
        if len(_MEMO) >= _MEMO_MAX:
            for k in list(_MEMO)[: _MEMO_MAX // 4]:
                _MEMO.pop(k, None)
        _MEMO[key] = got
    return got

def intent_url(cid, headline, tags, site="https://blackout.network"):
    """x.com compose link: headline (trimmed, never the tags) + story link + the tags, inside 280 characters."""
    h = re.sub(r"\s+", " ", headline or "").strip()
    names = [t.lstrip("#") for t in tags]
    budget = 280 - 24 - sum(len(t) + 2 for t in names)
    if len(h) > budget:
        cut = h[:max(8, budget - 1)]
        h = (cut.rsplit(" ", 1)[0] if " " in cut else cut).rstrip(",;:-\u2014\u2013 ") + "\u2026"
    href = "https://x.com/intent/post?text=" + quote(h, safe="") + "&url=" + quote(f"{site}/wire/{cid}?s=x", safe="")
    if names:
        href += "&hashtags=" + quote(",".join(names), safe=",")
    return href

_NWS_SRC_RX = re.compile(r"\bNational Weather Service\b|\bNWS\b", re.I)
_NWS_OFFICE_RX = re.compile(r"National Weather Service\s+(?:in\s+|office\s+in\s+)?([A-Z][A-Za-z .'/-]+?),\s*([A-Z]{2})\b")


def is_nws_item(it):
    return bool(_NWS_SRC_RX.search(str(it.get("s") or "") + " " + str(it.get("d") or ""))) or "weather.gov" in (it.get("src") or [])


def nws_office_fix(tags, it):
    """Dec 4 2026 (t459u): on NWS alerts the issuing office is not the place. Drop office-city tags (#Galveston from
    "Houston/Galveston", #LakeCharles, #Mobile ...) unless the warned area itself names that place, turn a bare county label
    ("Harris, TX") into #HarrisCounty (#...Parish in Louisiana), and drop the #NWS source tag. Tags stay word-boundary checked."""
    if not tags or not is_nws_item(it): return list(tags or [])
    loc = str(it.get("loc") or "")
    office = set()
    for m in _NWS_OFFICE_RX.finditer(str(it.get("s") or "") + " " + str(it.get("d") or "")):
        raw = m.group(1).strip()
        office.add(pascal(raw).lower())
        for part in raw.split("/"):
            if part.strip(): office.add(pascal(part.strip()).lower())
    counties = {}
    for chunk in loc.split(";"):
        bits = [b.strip() for b in chunk.split(",") if b.strip()]
        if len(bits) >= 2 and re.fullmatch(r"[A-Z]{2}", bits[1]) and not re.search(r"\b(?:County|Parish|City|Borough)\b", bits[0]):
            suffix = "Parish" if bits[1] == "LA" else "County"
            counties[pascal(bits[0]).lower()] = pascal(bits[0]) + suffix
    out, seen = [], set()
    for t in tags:
        b = t.lstrip("#"); bl = b.lower()
        if bl in ("nws", "noaa"): continue
        if bl in counties: t = "#" + counties[bl]; bl = t[1:].lower()
        elif bl in office and not any(pascal(p.strip()).lower() == bl for ch in loc.split(";") for p in ch.split(",")[:1]):
            continue
        if bl not in seen:
            seen.add(bl); out.append(t)
    return out


def attach(it, rewrite_xu=True):
    """Set it['tg'] (5-7 tags) on a Wire item in place; refresh the Post-on-X link so it posts the same tags. Idempotent and cheap."""
    if not isinstance(it, dict):
        return it
    cur = it.get("tg")
    if isinstance(cur, list) and len(cur) >= MIN_TAGS and all(isinstance(t, str) and t.startswith("#") for t in cur):
        # still inject missing city / full state / country when the story has location data (Matt t340u-t342u)
        try:
            import location_tags as LT
            new_tg = LT.ensure_location_tags(cur, it.get("loc") or "", it.get("h") or "", (it.get("d") or it.get("s") or ""), max_hashtags=MAX_TAGS)
            new_tg = nws_office_fix(new_tg or list(cur), it)
            if new_tg and new_tg != list(cur):
                it["tg"] = new_tg
                if rewrite_xu and not it.get("a") and it.get("id") and (it.get("xu") or "").startswith("https://x.com/intent/post"):
                    it["xu"] = intent_url(it["id"], it.get("h") or "", new_tg)
        except Exception:
            pass
        return it
    try:
        tg = tags_for_item(it)
    except Exception:
        tg = ["#Global", "#News", "#BreakingNews", "#Developing", "#Alert", "#WorldNews"]
    try: tg = nws_office_fix(tg, it) or tg
    except Exception: pass
    it["tg"] = tg
    if rewrite_xu and not it.get("a") and it.get("id") and (it.get("xu") or "").startswith("https://x.com/intent/post"):
        it["xu"] = intent_url(it["id"], it.get("h") or "", tg)
    return it

def attach_all(items, rewrite_xu=True):
    for it in items or ():
        attach(it, rewrite_xu)
    return items
