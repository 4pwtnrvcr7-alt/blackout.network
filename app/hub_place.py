"""Readable place for cloud-hub Wire stories (Dec 1 2026, Matt pt94u: "Regional data needs city state country. Or not listed.").

Offline only: the bundled gazetteer geo.py already ships (GeoNames cities + admin1 + countries, Census places and counties,
NWS zones). No network, no paid API, no new data files. Order:
  1. a structured place from the feed itself (USGS / EMSC place string, NWS zones, Environment Agency area, Seattle 911 address);
  2. the headline, then the source summary (City, ST; County; city names; states; countries);
  3. well-known national figures and institutions (White House, Melania Trump, Pentagon, Kremlin, Downing Street, …);
  4. the outlet's home (a local TV station's market, or a national outlet's country) when the text names no place — never when the story is about another country's leaders or a world institution;
  5. nothing -> None. The Wire then shows "Not listed", never "Global" (only a story that is really worldwide reads "Global").
Labels: "City, ST, USA" / "City, State, Country" / "City, Country" / "State, Country" / "Country".
"""
import re, sqlite3, threading
import geo

VERSION = 6          # v6 (Dec 5 2026, t602u): headline-named country (in Ukraine, Nigerian villages) beats the outlet's home; rows placed from the outlet are re-checked. v4 (Dec 4 2026, Matt t527u/t528u): datelines (ROCHESTER, N.Y., Dec. 4 /PRNewswire/), AP state abbreviations and body text; published rows with no place are re-located
                     # v5 (Dec 5 2026, Matt t602u): outlet-home labels are re-checked (a Chinese tunnel fire from a Winnipeg paper, a Kyiv strike from a Detroit station); published rows placed from the outlet are re-located
                     # v3 (Dec 2 2026): origin phrases ("are from Australia") are not places; published rows with one are re-located
_LK = threading.RLock()

# ------------------------------------------------------------------ outlet homes (wire_hub_sources names)
# local: (city, admin, cc) - the station/paper's market; text places in the same state/country win.
# country: the outlet's country (national outlet) - used to disambiguate text, and as a country-only fallback.
# ctx: country used only to disambiguate text (mixed national/world feeds), never as a fallback.
def _L(spec):
    out = {}
    for ln in spec.strip().splitlines():
        n, rest = ln.split("=", 1)
        p = [x.strip() for x in rest.split(",")]
        out[n.strip()] = tuple(p)
    return out
LOCAL = _L("""
11Alive=Atlanta,GA
12News=Phoenix,AZ
6abc Philadelphia=Philadelphia,PA|NJ|DE
9NEWS Denver=Denver,CO
ABC10=Sacramento,CA
ABC11 Raleigh-Durham=Raleigh,NC
ABC13 Houston=Houston,TX
ABC15 Arizona=Phoenix,AZ
ABC4 Utah=Salt Lake City,UT
ABC7 San Francisco=San Francisco,CA
Action News 5=Memphis,TN|MS|AR
Boston 25 News=Boston,MA
CBS17=Raleigh,NC
Cleveland.com=Cleveland,OH
FOX 10 Phoenix=Phoenix,AZ
FOX 11 Los Angeles=Los Angeles,CA
FOX 13 Seattle=Seattle,WA
FOX 13 Tampa Bay=Tampa,FL
FOX 2 Detroit=Detroit,MI
FOX 26 Houston=Houston,TX
FOX 29 Philadelphia=Philadelphia,PA|NJ|DE
FOX 32 Chicago=Chicago,IL
FOX 35 Orlando=Orlando,FL
FOX 4 Dallas=Dallas,TX
FOX 5 Atlanta=Atlanta,GA
FOX 5 DC=Washington,DC|MD|VA
FOX 5 New York=New York City,NY|NJ|CT
FOX 8 Cleveland=Cleveland,OH
FOX 9 Minneapolis=Minneapolis,MN
FOX31 Denver=Denver,CO
FOX59=Indianapolis,IN
First Coast News=Jacksonville,FL
KALB=Alexandria,LA
KCBD=Lubbock,TX
KCCI=Des Moines,IA
KCRA=Sacramento,CA
KENS 5=San Antonio,TX
KETV=Omaha,NE
KFOR=Oklahoma City,OK
KGET=Bakersfield,CA
KGW=Portland,OR|WA
KHOU=Houston,TX
KIII=Corpus Christi,TX
KING 5=Seattle,WA
KIRO 7=Seattle,WA
KMBC=Kansas City,MO|KS
KOAT=Albuquerque,NM
KOLD=Tucson,AZ
KPLCTV=Lake Charles,LA
KPRC Houston=Houston,TX
KPTV=Portland,OR|WA
KREM=Spokane,WA
KRON4=San Francisco,CA
KSAT=San Antonio,TX
KSDK=St. Louis,MO
KSL=Salt Lake City,UT
KSLA=Shreveport,LA|TX|AR
KTLA=Los Angeles,CA
KTVB=Boise,ID
KTVU=Oakland,CA
KVUE=Austin,TX
KWTX=Waco,TX
KXAN=Austin,TX
Local 10 Miami=Miami,FL
Los Angeles Times=Los Angeles,CA
NBC Bay Area=San Jose,CA
NBC Boston=Boston,MA
NBC Chicago=Chicago,IL
NBC DFW=Dallas,TX
NBC Los Angeles=Los Angeles,CA
NBC Miami=Miami,FL
NBC New York=New York City,NY|NJ|CT
NBC Philadelphia=Philadelphia,PA|NJ|DE
NBC San Diego=San Diego,CA
NBC Washington=Washington,DC|MD|VA
NEWS CENTER Maine=Portland,ME
NOLA.com=New Orleans,LA
News4JAX=Jacksonville,FL
PIX11=New York City,NY|NJ|CT
Seattle Fire Department=Seattle,WA
Star Tribune=Minneapolis,MN
Syracuse.com=Syracuse,NY
The Oregonian=Portland,OR|WA
WAFB=Baton Rouge,LA
WAPT=Jackson,MS
WATE=Knoxville,TN
WAVY=Norfolk,VA|NC
WBAL-TV=Baltimore,MD
WBIR=Knoxville,TN
WBRC=Birmingham,AL
WCNC=Charlotte,NC
WCPO=Cincinnati,OH|KY
WCVB=Boston,MA
WDIV ClickOnDetroit=Detroit,MI
WDSU=New Orleans,LA
WESH=Orlando,FL
WFAA=Dallas,TX
WFLA=Tampa,FL
WFTV=Orlando,FL
WGAL=Lancaster,PA
WGN-TV=Chicago,IL
WGRZ=Buffalo,NY
WHAS=Louisville,KY|IN
WHIO=Dayton,OH
WISN=Milwaukee,WI
WISTV=Columbia,SC
WJCL=Savannah,GA|SC
WKBN=Youngstown,OH
WKMG ClickOrlando=Orlando,FL
WKRN=Nashville,TN
WKYC=Cleveland,OH
WLBT=Jackson,MS
WLKY=Louisville,KY|IN
WLTX=Columbia,SC
WLWT=Cincinnati,OH|KY
WMAZ=Macon,GA
WMUR=Manchester,NH
WNDU=South Bend,IN|MI
WNEP=Scranton,PA
WPBF=West Palm Beach,FL
WPRI=Providence,RI
WPXI=Pittsburgh,PA
WQAD=Moline,IL|IA
WRAL=Raleigh,NC
WREG=Memphis,TN|MS|AR
WRIC=Richmond,VA
WSB-TV=Atlanta,GA
WSFA=Montgomery,AL
WSVN=Miami,FL
WTAE=Pittsburgh,PA
WTHR=Indianapolis,IN
WTNH=New Haven,CT
WTOC=Savannah,GA|SC
WTSP=Tampa,FL
WTVG=Toledo,OH|MI
WUSA9=Washington,DC|MD|VA
WVTM=Birmingham,AL
WXII=Winston-Salem,NC
WXYZ=Detroit,MI
WYFF=Greenville,SC
WZZM=Grand Rapids,MI
azfamily=Phoenix,AZ
Brisbane Times=Brisbane,AU.04
The Sydney Morning Herald=Sydney,AU.02
CityNews=Toronto,CA.08
Toronto Sun=Toronto,CA.08
Evening Standard=London,GB.ENG
ABC7 New York=New York,NY|NJ|CT
CBS New York=New York,NY|NJ|CT
amNY=New York,NY
Gothamist=New York,NY|NJ
New York Post Metro=New York,NY
SILive=Staten Island,NY
Brooklyn Paper=Brooklyn,NY
QNS=Queens,NY
CBS Boston=Boston,MA|NH|RI
22News WWLP=Springfield,MA
NBC5 WPTZ=Burlington,VT|NY
CBS Philadelphia=Philadelphia,PA|NJ|DE
The Philadelphia Inquirer=Philadelphia,PA|NJ
PhillyVoice=Philadelphia,PA
WTOP=Washington,DC|MD|VA
7News DC=Washington,DC|MD|VA
CBS Baltimore=Baltimore,MD
The Baltimore Banner=Baltimore,MD
NBC Connecticut=Hartford,CT
FOX61=Hartford,CT
WIVB=Buffalo,NY
NEWS10 ABC Albany=Albany,NY
WROC Rochester=Rochester,NY
NewsChannel 9 Syracuse=Syracuse,NY
FOX43=York,PA
abc27=Harrisburg,PA
YourErie=Erie,PA
WTAJ=Altoona,PA
CBS Pittsburgh=Pittsburgh,PA
Chicago Sun-Times=Chicago,IL
CBS Chicago=Chicago,IL
ABC7 Chicago=Chicago,IL
ABC7 Los Angeles=Los Angeles,CA
CBS San Francisco=San Francisco,CA
The San Francisco Standard=San Francisco,CA
Seattle Police SPD Blotter=Seattle,WA
MyNorthwest=Seattle,WA
KOIN 6=Portland,OR
CBS Colorado=Denver,CO
Dallas Police DPD Beat=Dallas,TX
WSVN 7News=Miami,FL
CBS Miami=Miami,FL
CBS Detroit=Detroit,MI
KSTP=Minneapolis,MN
FOX 2 St. Louis=St. Louis,MO|IL
WWL-TV=New Orleans,LA
WGNO=New Orleans,LA
WSOC-TV=Charlotte,NC|SC
WSMV 4=Nashville,TN
NewsChannel 5 Nashville=Nashville,TN
8NewsNow=Las Vegas,NV
NBC4 Columbus=Columbus,OH
KOCO=Oklahoma City,OK
KRQE=Albuquerque,NM
KTSM=El Paso,TX
ABC30 Fresno=Fresno,CA
WBTV=Charlotte,NC|SC
Ottawa Citizen Crime=Ottawa,CA.08
Vancouver Police Department=Vancouver,CA.02
Winnipeg Free Press=Winnipeg,CA.03
CityNews Calgary=Calgary,CA.01
CityNews Edmonton=Edmonton,CA.01
CityNews Ottawa=Ottawa,CA.08
Surrey Now-Leader=Surrey,CA.02
Riviera Maya News=Cancun,MX.23
Manchester Evening News=Manchester,GB.ENG
Liverpool Echo=Liverpool,GB.ENG
Birmingham Mail=Birmingham,GB.ENG
MyLondon=London,GB.ENG
Chronicle Live=Newcastle upon Tyne,GB.ENG
WalesOnline=Cardiff,GB.WLS
Bristol Post=Bristol,GB.ENG
Yorkshire Post Crime=Leeds,GB.ENG
Glasgow Live=Glasgow,GB.SCT
BBC London=London,GB.ENG
BBC Manchester=Manchester,GB.ENG
BBC Birmingham=Birmingham,GB.ENG
Global News BC=Vancouver,CA.02
Global News Calgary=Calgary,CA.01
Global News Edmonton=Edmonton,CA.01
Vancouver Is Awesome=Vancouver,CA.02
Hamilton Spectator=Hamilton,CA.08
SooToday=Sault Ste. Marie,CA.08
Polizei Berlin=Berlin,DE.16
Sur in English=Malaga,ES.51
Edinburgh Live=Edinburgh,GB.SCT
Nottingham Post=Nottingham,GB.ENG
Lancs Live=Preston,GB.ENG
Yorkshire Live=Huddersfield,GB.ENG
Stoke Sentinel=Stoke-on-Trent,GB.ENG
Plymouth Live=Plymouth,GB.ENG
BBC Leeds=Leeds,GB.ENG
BBC Merseyside=Liverpool,GB.ENG
WFSB=Hartford,CT
WCVB Local=Boston,MA
Patch NYC=New York,NY
WNYT=Albany,NY
WHEC=Rochester,NY
Syracuse.com Crime=Syracuse,NY
San Francisco Police dispatch (DataSF)=San Francisco,CA
Dallas Police active calls (Dallas OpenData)=Dallas,TX
""")
# State-wide US outlets (no single market city): state-only fallback.
STATE = {"AL.com": "AL", "MLive": "MI", "MassLive": "MA", "NJ.com": "NJ", "PennLive": "PA", "rfs.nsw.gov.au": "AU.02"}
COUNTRY = {"1News": "NZ", "ABC Australia": "AU", "SBS News": "AU", "NZ Herald": "NZ", "RNZ": "NZ", "Stuff": "NZ", "ANSA": "IT",
           "Bangkok Post": "TH", "Dawn": "PK", "Geo News": "PK", "GMA News": "PH", "Inquirer": "PH", "Rappler": "PH", "The Manila Times": "PH",
           "Hindustan Times": "IN", "India Today": "IN", "NDTV": "IN", "The Hindu": "IN", "Times of India": "IN",
           "Mexico News Daily": "MX", "Nation Kenya": "KE", "The Standard Kenya": "KE", "Notes from Poland": "PL",
           "Premium Times Nigeria": "NG", "Punch Nigeria": "NG", "Vanguard Nigeria": "NG", "RTE": "IE", "The Irish Times": "IE",
           "TheJournal.ie": "IE", "The Daily Star": "BD", "The Japan Times": "JP", "The Jerusalem Post": "IL", "The Times of Israel": "IL",
           "The Kathmandu Post": "NP", "The Kyiv Independent": "UA", "Ukrainska Pravda": "UA", "The Local France": "FR",
           "The Local Germany": "DE", "Yonhap": "KR", "Global News": "CA", "environment.data.gov.uk": "GB"}
# Dec 2 2026 (CD-30): homes of the new crime-coverage feeds (wire_hub_sources cd30_*)
STATE.update({'New Jersey Attorney General': 'NJ', 'PennLive Crime': 'PA', 'NJ.com Crime': 'NJ', 'MassLive Police & Fire': 'MA'})
COUNTRY.update({'Jamaica Gleaner': 'JM', 'Infobae Mexico': 'MX', 'CiberCuba English': 'CU', 'The Guardian UK Crime': 'GB', 'The Olive Press': 'ES', 'Euro Weekly News': 'ES', 'El Financiero': 'MX', 'Semana Colombia': 'CO', 'Infobae Colombia': 'CO', 'Prensa Libre Guatemala': 'GT', 'ANSA Cronaca': 'IT', 'Helsinki Times': 'FI', 'NOS Binnenland': 'NL', 'Irish Mirror Crime': 'IE'})
CTX = {"ABC News": "US", "CBS News": "US", "NBC News": "US", "NPR": "US", "Fox News": "US", "The New York Times": "US",
       "New York Post": "US", "UPI": "US", "weather.gov": "US", "nhc.noaa.gov": "US", "earthquake.usgs.gov": "US",
       "BBC News": "GB", "Daily Mail": "GB", "Daily Express": "GB", "Metro": "GB", "Sky News": "GB", "The Sun": "GB",
       "The Guardian": "GB", "The Straits Times": "SG", "CNA": "SG", "South China Morning Post": "HK"}
CTX.update({"RFI English": "FR"})   # CD-30
COUNTRY.update({"Dhaka Tribune": "BD", "IPN Moldova": "MD", "MyJoyOnline": "GH", "Tribune 242": "BS", "gov.uk all news and communications": "GB"})   # Dec 4 2026: national outlets that were "Not listed"
COUNTRY.update({"Ariana News": "AF", "Antigua Observer": "AG", "Albanian Telegraphic Agency": "AL", "PanARMENIAN": "AM", "Trend News Agency": "AZ", "N1 Bosnia": "BA", "Barbados Today": "BB", "Sidwaya": "BF", "MeteoAlarm Bulgaria": "BG", "The Daily Tribune Bahrain": "BH", "The Scoop Brunei": "BN", "Opinion Bolivia": "BO", "Bahamas Press": "BS", "The Voice Botswana": "BW", "Breaking Belize News": "BZ", "Actualite.cd": "CD", "Radio Ndeke Luka": "CF", "ADIAC Congo": "CG", "La Tercera": "CL", "Journal du Cameroun": "CM", "Expresso das Ilhas": "CV", "Dominica News Online": "DM", "El Comercio Ecuador": "EC", "Awate": "ER", "Gabon Review": "GA", "Now Grenada": "GD", "Civil.ge": "GE", "Guinee Matin": "GN", "Greek Reporter": "GR", "Proceso Honduras": "HN", "Le Nouvelliste": "HT", "Antara": "ID", "Iraqi News": "IQ", "Roya News": "JO", "AKIpress": "KG", "St Lucia Times": "LC", "Lie:zeit": "LI", "Ada Derana": "LK", "FrontPage Africa": "LR", "MeteoAlarm Lithuania": "LT", "Libya Herald": "LY", "Hespress English": "MA", "Monaco Life": "MC", "Vijesti": "ME", "Madagascar Tribune": "MG", "Marshall Islands Journal": "MH", "Meta.mk English": "MK", "Studio Tamani": "ML", "News.mn": "MN", "Times of Malta": "MT", "Defi Media": "MU", "Club of Mozambique": "MZ", "The Namibian": "NA", "Confidencial": "NI", "Times of Oman": "OM", "TVN Panama": "PA", "Andina": "PE", "Island Times Palau": "PW", "ABC Color": "PY", "Romania Insider": "RO", "N1 Serbia": "RS", "KT Press": "RW", "Solomon Islands Broadcasting": "SB", "The Slovak Spectator": "SK", "Sierra Leone Telegraph": "SL", "Libertas San Marino": "SM", "Seneweb": "SN", "Waterkant": "SR", "Eye Radio": "SS", "STP-Press": "ST", "Asia-Plus Tajikistan": "TJ", "Tatoli": "TL", "Mosaique FM": "TN", "Matangi Tonga": "TO", "The Independent Uganda": "UG", "La Diaria": "UY", "Gazeta.uz English": "UZ", "iWN SVG": "VC", "Cronica Uno": "VE", "Vanuatu Daily Post": "VU", "Yemen Press Agency": "YE"})  # CD-35 Wave 1 national mini-feeds
COUNTRY.update({"Diari Andorra": "AD", "Altaveu": "AD", "Consell General Andorra": "AD", "Diario Co Latino": "SV", "ContraPunto El Salvador": "SV", "SKNIS St Kitts and Nevis": "KN", "SKN Pulse": "KN", "BBS Bhutan": "BT", "Bhutan Times": "BT", "BPA Kiribati": "KI", "Laotian Times": "LA", "ReliefWeb Micronesia": "FM", "Talamua Online": "WS", "Samoa Newshub": "WS", "Tuvalu Ministry of Finance": "TV", "Tuvalu Fisheries Authority": "TV", "Chronicles of Turkmenistan": "TM", "Libnanews": "LB", "Annahar": "LB", "PNN Palestine": "PS", "Al-Quds Palestine": "PS", "Doha News": "QA", "Gulf Times Qatar": "QA", "Correio da Kianda": "AO", "Expansao Angola": "AO", "Comoresinfos": "KM", "AIP Ivory Coast": "CI", "Linfodrome": "CI", "La Nation Djibouti": "DJ", "ReliefWeb Djibouti": "DJ", "Ahora EG": "GQ", "Eswatini Observer": "SZ", "The Alkamba Times": "GM", "Gambiana": "GM", "Public Eye Lesotho": "LS", "Government of Lesotho": "LS", "Le Sahel Niger": "NE", "Agence Nigerienne de Presse": "NE", "Seychelles Broadcasting Corporation": "SC"})  # CD-35 Wave 2 national mini-feeds
# Dec 2 2026 (CD-27): homes for official political / figures feeds (public event locations still come from the story text)
CTX.update({
    "White House news": "US", "White House presidential actions": "US",
    "White House remarks": "US", "White House fact sheets": "US",
    "White House briefings and statements": "US",
    "Federal Register presidential documents RSS": "US",
    "Federal Register executive orders": "US",
    "Federal Register proclamations": "US",
    "Federal Register presidential memoranda": "US",
    "U.S. Air Force news": "US", "DoD releases": "US",
    "U.S. Department of Defense": "US",
    "U.S. Marine Corps news": "US", "U.S. Space Force news": "US",
    "USTR RSS": "US", "DOJ speeches": "US", "VA news": "US",
    "Congress.gov most-viewed bills": "US",
    "Speaker of the House": "US",
    "Office of the Director of National Intelligence": "US",
    "SEC EDGAR Tesla filings": "US", "SEC EDGAR Apple filings": "US",
    "SEC EDGAR Microsoft filings": "US", "SEC EDGAR Amazon filings": "US",
    "SEC EDGAR Meta filings": "US", "SEC EDGAR Alphabet filings": "US",
    "SEC EDGAR NVIDIA filings": "US",
    "NPR Politics": "US", "CBS News Politics": "US", "ABC News Politics": "US",
    "Fox News Politics": "US", "The New York Times Politics": "US",
    "Roll Call": "US", "The Hill Administration": "US",
    "Microsoft news": "US", "Microsoft blog": "US", "Amazon news": "US",
    "Google The Keyword": "US", "Apple Newsroom": "US", "NVIDIA blog": "US",
    "OpenAI news": "US", "Meta newsroom": "US",
})
COUNTRY.update({
    "UK Prime Minister's Office": "GB", "UK Cabinet Office": "GB",
    "gov.uk FCDO": "GB", "BBC News Politics": "GB", "The Guardian Politics": "GB",
    "Governo italiano": "IT",
    "Australian Prime Minister RSS": "AU",
    "Presidencia do Brasil (Planalto)": "BR",
    "New Zealand Beehive (ministerial)": "NZ",
    "Presidency of South Africa": "ZA", "Government of South Africa": "ZA",
    "President of Kenya": "KE",
    "Indonesia Cabinet Secretariat": "ID",
    "Canada PM news": "CA",
})

# Dec 2 2026 (Matt t287u): homes of the global UFO / UAP feeds (wire_hub_sources ufo_*). CTX only disambiguates a place named in the text;
# COUNTRY is the fallback label for an outlet that only covers its own country.
CTX.update({"NewsNation UFOs": "US", "New York Post UFOs": "US", "MUFON": "US", "UFOnut": "US", "The Black Vault": "US", "Sol Foundation": "US",
            "Metro UFOs": "GB", "Metro Aliens": "GB", "Express UFOs": "GB", "The Guardian UFOs": "GB",
            "Revista UFO Brasil": "BR", "UfoItalia": "IT", "Skandinavisk UFO Information": "DK", "The Oz Files": "AU"})
COUNTRY.update({"Ovnis.com.mx": "MX"})

def source_home(name):
    """{'cc', 'a1', 'a1s', 'city', 'mode'} for a hub source name, or {}. a1 = the market's own state; a1s = every state it covers."""
    n = (name or "").strip()
    if n in LOCAL:
        city, adm = LOCAL[n]
        sts = adm.split("|")
        if "." in sts[0]:
            return {"cc": sts[0].split(".")[0], "a1": sts[0], "a1s": [sts[0]], "city": city, "mode": "local"}
        return {"cc": "US", "a1": "US." + sts[0], "a1s": ["US." + x for x in sts], "city": city, "mode": "local"}
    if n in STATE:
        a = STATE[n]; a = a if "." in a else "US." + a
        return {"cc": a.split(".")[0], "a1": a, "a1s": [a], "city": None, "mode": "state"}
    if n in COUNTRY: return {"cc": COUNTRY[n], "a1": None, "a1s": [], "city": None, "mode": "country"}
    if n in CTX: return {"cc": CTX[n], "a1": None, "a1s": [], "city": None, "mode": "ctx"}
    m = re.match(r"^([A-Z][A-Za-z .'\u2019\-]{2,40}):\s", n)      # official "South Africa: South African Weather Service" feeds name their own country
    if m:
        ccs = {r for kind, r in (geo.gaz().idx.get(geo.key_of(m.group(1))) or []) if kind == "country"}
        if len(ccs) == 1: return {"cc": next(iter(ccs)), "a1": None, "a1s": [], "city": None, "mode": "country"}
    return {}

# ------------------------------------------------------------------ labels
_ADM_CC = {"US", "CA", "AU", "IN", "GB", "MX", "BR", "NG", "ZA", "PH", "CN", "JP", "DE", "IT", "ES", "FR", "PK", "NZ"}
_CNAME = {"US": "USA", "GB": "United Kingdom", "KR": "South Korea", "KP": "North Korea", "CD": "DR Congo", "RU": "Russia",
          "IR": "Iran", "SY": "Syria", "VN": "Vietnam", "LA": "Laos", "TW": "Taiwan", "BO": "Bolivia", "VE": "Venezuela", "TZ": "Tanzania",
          "MD": "Moldova", "PS": "Palestine", "CZ": "Czechia", "MK": "North Macedonia", "BN": "Brunei", "FM": "Micronesia"}

def country_name(cc):
    if not cc: return ""
    if cc in _CNAME: return _CNAME[cc]
    return ((geo.gaz().countries.get(cc) or {}).get("name") or cc)

def admin_name(a1):
    if not a1: return ""
    a = geo.gaz().admin1.get(a1) or {}
    return a.get("name") or ""

def label(city=None, a1=None, cc=None):
    cc = cc or (a1.split(".")[0] if a1 else None)
    if not cc: return city or ""
    parts = []
    if city: parts.append(city)
    if a1 and cc == "US":
        st = a1.split(".")[1]
        parts.append(st if city else ("Washington State" if st == "WA" else (admin_name(a1) or st)))
    elif a1 and (cc in _ADM_CC or not city):
        an = admin_name(a1)
        if an and (not city or geo.key_of(an) != geo.key_of(city)) and not re.search(r"\d", an): parts.append(an)
    cn = country_name(cc)
    if not parts or geo.key_of(parts[-1]) != geo.key_of(cn): parts.append(cn)
    if cc == "US" and city and geo.key_of(city) in ("washington", "washington d c") and a1 == "US.DC": parts = ["Washington", "DC", "USA"]
    return ", ".join(parts)

# ------------------------------------------------------------------ lookups
_US_ST = {}
def _us_states():
    if not _US_ST:
        G = geo.gaz()
        for code, a in G.admin1.items():
            if code.startswith("US.") and a.get("postal"):
                _US_ST[geo.key_of(a["name"])] = code; _US_ST[a["postal"].lower()] = code
        for k, v in geo._AP_ADMIN.items(): _US_ST.setdefault(k, "US." + v)
        _US_ST["d c"] = _US_ST["dc"] = "US.DC"
    return _US_ST

def cities(name, cc=None, a1=None):
    """Every gazetteer + Census/small-place town of that name (optionally in cc / admin1), biggest first."""
    k = geo.key_of(re.sub(r"^(?:the)\s+", "", (name or "").strip(), flags=re.I))
    k = re.sub(r"^saint ", "st ", k) if k.startswith("saint ") else k
    keys = {k, re.sub(r"^st ", "saint ", k)}
    if not k or len(k) < 3: return []
    G = geo.gaz(); out = []; seen = set()
    for kk in keys:
        for kind, idx in (G.idx.get(kk) or []):
            if kind not in ("city", "cityalt"): continue
            c = G.city(idx)
            if cc and c["cc"] != cc: continue
            if a1 and c["a1"] != a1: continue
            key = (round(c["lat"], 1), round(c["lon"], 1))
            if key in seen: continue
            seen.add(key); out.append({"name": c["name"], "lat": c["lat"], "lon": c["lon"], "cc": c["cc"], "a1": c["a1"], "pop": c.get("pop") or 0, "alt": kind == "cityalt"})
    p = geo._small_db()
    if p:
        try:
            con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
            try:
                for kk in keys:
                    for nm, la, lo, c2, a, pop in con.execute("SELECT name, lat, lon, cc, a1, pop FROM p WHERE k=?", (kk,)):
                        if cc and c2 != cc: continue
                        if a1 and a != a1: continue
                        if geo.key_of(nm).endswith(" county"): continue
                        key = (round(la, 1), round(lo, 1))
                        if key in seen: continue
                        seen.add(key); out.append({"name": nm, "lat": la, "lon": lo, "cc": c2, "a1": a, "pop": pop or 0, "alt": False})
            finally: con.close()
        except sqlite3.Error: pass
    out.sort(key=lambda x: -int(x["pop"] or 0))
    return out

def _unique(L):
    if not L: return None
    if len(L) == 1: return L[0]
    a, b = int(L[0]["pop"] or 0), int(L[1]["pop"] or 0)
    if a > 0 and b * 3 <= a: return L[0]
    if len({x["a1"] for x in L}) == 1 and a > 0: return L[0]     # same name twice in one state (Census + GeoNames copies)
    return None

def counties(name, a1=None):
    N = geo.nws_data()
    rows = {}
    for z in (N.get("byname") or {}).get(("*", geo.key_of(re.sub(r"^Saint ", "St ", name))), []) or []:
        if not z["code"].startswith("C"): continue
        if a1 and "US." + z["st"] != a1: continue
        rows[z["st"]] = z
    return list(rows.values())

# ------------------------------------------------------------------ text
_STOPCAP = set("""the a an and or but of in on at to for from by with after before as is are was were be been has have had it its this that these those
new old more most man woman men women boy girl child children teen teens family families people person police officer officers deputies deputy
suspect suspects driver drivers crash fire shooting shot killed dead death dies died arrested arrest charged charges court judge jury
man's woman's investigators investigation report reports update breaking exclusive watch video live photos says said dozens hundreds
north south east west northeast northwest southeast southwest central downtown midtown uptown northern southern eastern western inner city
monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october november december
thanksgiving christmas holiday black friday cyber state county city town village street road highway avenue boulevard park mall school
university college hospital church airport station metro bridge river lake beach island valley mountain bay port harbor harbour
first second third one two three four five six seven eight nine ten us u.s. ice fbi cdc dea atf impd nypd lapd amber alert
ferry service power water sewer bank home homes house car cars truck bus boat plane train storm storms flood floods snow rain wind
crews crew firefighters rescue rescuers officials residents authorities governor mayor sheriff troopers trooper coroner jail prison
special brother sister mother father son daughter wife husband grandmother couple neighbors friends victims victim survivors
heavy fatal deadly serious major minor unexplained stolen brutal shocking urgent vigilant hope liberty union independence
memorial justice pleasant plenty enterprise success commerce industry harmony friendship""".split())
_CAPSPAN = re.compile(r"\b(?:St\.\s|Saint\s|Fort\s|Mount\s|Mt\.\s|Port\s|San\s|Santa\s|Los\s|Las\s|El\s|La\s|New\s|North\s|South\s|East\s|West\s|Lake\s|Glen\s|Cedar\s)?[A-Z][a-zA-Z'\-]+(?:\s[A-Z][a-zA-Z'\-]+){0,2}")
_CITY_ST = re.compile(r"\b([A-Z][a-zA-Z.'\-]+(?:\s[A-Z][a-zA-Z.'\-]+){0,3}),\s*(Ala|Ariz|Ark|Calif|Colo|Conn|Del|Fla|Ga|Ill|Ind|Kan|Ky|La|Mass|Md|Mich|Minn|Miss|Mo|Mont|Neb|Nev|Okla|Ore|Pa|Tenn|Tex|Va|Vt|Wash|Wis|Wyo|[A-Z]{2}|[A-Z][a-z]+(?:\s[A-Z][a-z]+)?)\b\.?")
_GLOBAL = re.compile(r"\b(?:worldwide|global(?:ly)?|around the world|across the world|world's|international(?:ly)?|pandemic|across the globe)\b", re.I)
_REGION = [(re.compile(p, re.I), lab) for p, lab in (
    (r"\bStrait of Hormuz\b", "Strait of Hormuz"), (r"\bRed Sea\b", "Red Sea"), (r"\bSouth China Sea\b", "South China Sea"),
    (r"\bGulf of Mexico\b", "Gulf of Mexico"), (r"\bBlack Sea\b", "Black Sea"), (r"\bTaiwan Strait\b", "Taiwan Strait"),
    (r"\bGulf of Aden\b", "Gulf of Aden"), (r"\bPersian Gulf\b", "Persian Gulf"), (r"\bKorean Peninsula\b", "Korean Peninsula"),
    (r"\bRing of Fire\b", "Pacific Ring of Fire"), (r"\bSouth Sandwich Islands\b", "South Sandwich Islands"),
    (r"\bMid-Atlantic Ridge\b", "Mid-Atlantic Ridge"), (r"\bGaza\b", "Gaza, Palestine"), (r"\bWest Bank\b", "West Bank, Palestine"),
    (r"\bClare Valley\b", "Clare Valley, South Australia, Australia|AU|AU.05"), (r"\bBarossa(?: Valley)?\b", "Barossa Valley, South Australia, Australia|AU|AU.05"),
    (r"\bHunter Valley\b", "Hunter Valley, New South Wales, Australia|AU|AU.02"), (r"\bYarra Valley\b", "Yarra Valley, Victoria, Australia|AU|AU.07"),
    (r"\bBlue Mountains\b", "Blue Mountains, New South Wales, Australia|AU|AU.02"), (r"\bGold Coast\b(?=.*(?:Queensland|Qld|Australia|Surfers))", "Gold Coast, Queensland, Australia|AU|AU.04"))]

# Common misspellings / variants (Matt t102u) -> the gazetteer spelling. Whole words, case-insensitive.
_MISSPELL = [(re.compile(r"\b%s\b" % a, re.I), b) for a, b in (
    (r"Los\s+Ang(?:les|elas|eles|lees|elis)", "Los Angeles"), (r"Lou?isi?ann?a|Louisana|Loisiana|Lousiana", "Louisiana"),
    (r"Pennsyl?vani?a|Pennslyvania|Pensylvania|Pennsylvannia", "Pennsylvania"), (r"Massach?uss?ett?s|Massachussetts|Massachusets", "Massachusetts"),
    (r"Tennesse|Tennesee|Tenessee", "Tennessee"), (r"Missis?sipp?i", "Mississippi"), (r"Floridia|Flordia|Florda", "Florida"),
    (r"Californina|Califronia|Califorina|Calfornia", "California"), (r"Kyev|Kiev|Kiyv", "Kyiv"), (r"Conneticut|Connecticutt", "Connecticut"),
    (r"Cincinatti|Cincinnatti", "Cincinnati"), (r"Pittsburg(?=\s*,?\s*(?:PA|Pennsylvania)\b)", "Pittsburgh"), (r"Albuquerque|Albequerque|Alburquerque", "Albuquerque"),
    (r"Philidelphia|Philadephia|Philadelpia", "Philadelphia"), (r"Phillipines|Philipines|Phillippines", "Philippines"),
    (r"Columbia(?=\s+(?:president|government|cartel|Bogota))", "Colombia"), (r"Arizonia", "Arizona"), (r"Oklahome", "Oklahoma"),
    (r"Wisconson", "Wisconsin"), (r"Minnesotta", "Minnesota"), (r"Missourri", "Missouri"), (r"Kentuckey", "Kentucky"),
    (r"Bejing|Peking", "Beijing"), (r"Bombay", "Mumbai"), (r"Calcutta", "Kolkata"), (r"Madras", "Chennai"), (r"Odessa(?=.*Ukrain)", "Odesa"),
    (r"New\s+Dehli", "New Delhi"), (r"Dehli", "Delhi"), (r"Tuscon", "Tucson"), (r"Pheonix", "Phoenix"), (r"Sacremento", "Sacramento"))]

_CLUE = {
    "losangeles": r"SoCal|Southern California|LAPD|LAFD|LASD|Hollywood|\bLAX\b|Orange County|Pasadena|Santa Monica|Beverly Hills|California|Calif\b|Lakers|Dodgers|Clippers|San Fernando|Long Beach|Inglewood|Malibu|Compton|Burbank|Glendale|Canoga Park|Van Nuys|Venice Beach|L\.A\.",
    "louisiana": r"New Orleans|Baton Rouge|Shreveport|Lafayette|Lake Charles|Gulf Coast|\bparish\b|NOPD|Louisiana|Bossier|Metairie|Houma|Monroe|Alexandria|Bourbon Street|Saints\b",
    "wa_state": r"Seattle|Tacoma|Spokane|Olympia|Puget Sound|Pacific Northwest|Yakima|Bellingham|Everett|Bellevue|Vancouver,? Wash|King County|Pierce County|Snohomish|Sea-Tac|Kitsap|Tri-Cities|Wenatchee|Washington State|Cascades",
    "dc": r"White House|Capitol|Pentagon|Congress|federal|Potomac|\bD\.?C\.?\b|Senate|Supreme Court|National Mall|Beltway|Capitol Hill|Georgetown|Arlington",
    "ga_state": r"Atlanta|Savannah|Fulton County|Augusta|\bGBI\b|Macon|Athens|Gwinnett|Cobb County|DeKalb|Columbus|Valdosta|Albany, Ga|, GA\b|Ga\.|Peach State|Kemp\b",
    "ga_country": r"Tbilisi|Caucasus|Black Sea|Russia|South Ossetia|Abkhazia|Georgian Dream|Kobakhidze|Batumi|Kutaisi|\bEU\b|European Union|Kremlin|Moscow|Armenia|Azerbaijan",
    "canada": r"Canada|Canadian|Ontario|Quebec|British Columbia|Alberta|Manitoba|Saskatchewan|Nova Scotia|Toronto|Montreal|Vancouver(?!,? Wash)|Calgary|Edmonton|Ottawa|Winnipeg|RCMP|\bB\.?C\.?\b|\bON\b|\bQC\b",
}
_CLUE = {k: re.compile(v, re.I if k not in ("canada",) else 0) for k, v in _CLUE.items()}

def _score(k, text, home, a1=None):
    n = len(_CLUE[k].findall(text or ""))
    if a1 and a1 in ((home or {}).get("a1s") or []): n += 1.5         # the outlet's own state counts as a clue
    return n

def disambiguate(text, home=None):
    """Context clues for names people mix up (Matt t102u): LA / L.A., Washington, Georgia, CA. Returns rewritten text."""
    t = text or ""
    for rx, rep in _MISSPELL: t = rx.sub(rep, t)
    t = re.sub(r"\bL\.A\.(?=\s|$|[,;:)'\u2019])", "Los Angeles", t)
    t = re.sub(r"\bL\.A\.'?s\b", "Los Angeles", t)
    # bare "LA" (not ", LA" postal - _city_state reads that from the raw text): Los Angeles vs Louisiana by clues + the outlet's state
    if re.search(r"(?<![,.])\s\bLA\b|^LA\b", t):
        la = _score("losangeles", t, home, "US.CA"); lou = _score("louisiana", t, home, "US.LA")
        rep = "Louisiana" if lou > la else "Los Angeles"
        t = re.sub(r"(?<!,)(?<!, )\bLA\b(?!\.)", rep, t)
    # "Washington" alone: the state when the story's clues are Seattle / Puget Sound / a Washington-state outlet, else geo's DC rule
    if re.search(r"\bWashington\b(?!\s+(?:State|Post|Times|Examiner|Nationals|Commanders|Wizards|Capitals|Monument|Street|Avenue|Ave|Blvd|County|Township|Heights|Square|Park))(?!,\s*D\.?C)", t):
        ws = _score("wa_state", t, home, "US.WA"); dc = _score("dc", t, home, "US.DC")
        if ws > dc:
            t = re.sub(r"\bWashington\b(?!\s+(?:State|Post|Times|County|Street|Avenue|Ave|Blvd))", "Washington State", t)
    return t

def _georgia(text, home):
    """'Georgia' -> 'US' (the state) / 'GE' (the country) / None when the text has no Georgia or no clue either way."""
    if not re.search(r"\bGeorgia(?:n)?\b", text or ""): return None
    us = _score("ga_state", text, home, "US.GA"); ge = _score("ga_country", text, home)
    if re.search(r"\bGeorgian\b", text or "") and not re.search(r"Georgian (?:Bay|Court|Terrace|style|era|architecture)", text or ""): ge += 1
    if us > ge: return "US"
    if ge > us: return "GE"
    return "US" if (home or {}).get("cc") == "US" else None

def _prep(text, home):
    t = disambiguate(text or "", home)
    au = (home or {}).get("cc") == "AU" or bool(re.search(r"Perth|Western Australia|Fremantle|Kimberley|Pilbara|Bunbury", t))
    t = re.sub(r"\bWA's\b", "Western Australia's" if au else "Washington State's", t)
    t = re.sub(r"\bWA\b(?!\s*\d)(?<!,\sWA)", "Western Australia" if au else "Washington State", t)
    t = re.sub(r"\bNSW\b", "New South Wales", t)
    t = re.sub(r"\bQld\b|\bQLD\b", "Queensland", t)
    t = re.sub(r"\bNZ\b", "New Zealand", t)
    return t

def _city_state(text, home=None):
    """'Tacoma, WA' / 'Las Vegas, Nevada' / 'Toronto, CA' (Canada clue). Two-letter codes count only in this comma form."""
    t = disambiguate(text or "", home)
    for m in _CITY_ST.finditer(t):
        code = m.group(2)
        st = _us_states().get(geo.key_of(code))
        if not st: continue
        if len(code) == 2 and not code.isupper(): continue
        nm = re.sub(r"^(?:In|At|Near|From|Of|The)\s+", "", m.group(1))
        words = nm.split()
        canada = code == "CA" and _CLUE["canada"].search(t) and not re.search(r"California|Calif\b", t)
        for i in range(len(words)):          # "Murder suspect Tucumcari, N.M." -> longest place tail
            sub = " ".join(words[i:])
            if geo.key_of(sub) in _STOPCAP: continue
            hit = _unique(cities(sub, "CA")) if canada else _unique(cities(sub, "US", st))
            if hit: return dict(hit, level="city", how="city_state")
        if len(code) > 2 and not canada:        # a written-out state name ("..., Nevada") still names the state
            return {"name": None, "cc": "US", "a1": st, "level": "state", "how": "city_state"}
    return None

def _county(text, home):
    a1s = (home or {}).get("a1s") if (home or {}).get("cc") == "US" else None
    for m in geo.COUNTY_RE.finditer(text or ""):
        nm = m.group(1)
        sts = re.findall(r"\b(?:%s)\b" % "|".join(sorted({k for k in _us_states() if len(k) > 3}, key=len, reverse=True)), (text or "")[m.end():m.end() + 30], re.I)
        L = counties(nm)
        if sts:
            want = {_us_states().get(geo.key_of(s)) for s in sts}
            L2 = [z for z in L if "US." + z["st"] in want]
            if L2: L = L2
        if a1s and len(L) > 1:
            L2 = [z for z in L if "US." + z["st"] in a1s]
            if len(L2) > 1: L2 = [z for z in L2 if "US." + z["st"] == a1s[0]] or L2
            if L2: L = L2
        if len(L) == 1:
            z = L[0]
            return {"name": f"{z['name']} {m.group(2)}", "lat": z["lat"], "lon": z["lon"], "cc": "US", "a1": "US." + z["st"], "level": "county", "how": "county"}
    return None

def _extract(text, home):
    try:
        ex = geo.extract(text, ctx_cc=(home or {}).get("cc"))
        ch = geo.choose(ex)[0]
    except Exception:
        return None
    if not ch: return None
    lvl = ch.get("level")
    if lvl not in ("city", "state", "country"): return None
    out = {"cc": ch.get("cc"), "a1": ch.get("a1"), "level": lvl, "how": "text"}
    if lvl == "city":
        c = ch.get("city") or {}
        out.update(name=c.get("name") or ch.get("text"), lat=c.get("lat"), lon=c.get("lon"))
    return out

def _named_ccs(text):
    try: return {a["cc"] for a in geo.extract(text)["acc"] if a.get("level") in ("country", "state")}
    except Exception: return set()

def _scan(text, home, big_only=False):
    """Capitalised spans that are a town in the outlet's state/country (or, big_only, a world city of 500k+ with no rival)."""
    G = geo.gaz()
    cc = (home or {}).get("cc"); a1s = (home or {}).get("a1s") if (home or {}).get("mode") in ("local", "state") else None
    words = re.findall(r"[A-Za-z']+", text or "")
    title_case = len(words) >= 5 and sum(w[0].isupper() for w in words) / len(words) > 0.7
    best = None
    for m in _CAPSPAN.finditer(text or ""):
        span = m.group(0).strip()
        span = re.sub(r"'s$", "", span)
        if re.match(r"\s*(?:County|Parish|Township|Borough|Twp)\b", (text or "")[m.end():]): continue
        if re.search(r"\s(?:County|Parish|Township|Borough)$", span): continue
        toks = span.split()
        # every sub-span, longest first ("Cedar Hill family" -> "Cedar Hill")
        cands = [" ".join(toks[i:j]) for n in range(len(toks), 0, -1) for i in range(0, len(toks) - n + 1) for j in [i + n]]
        for s in cands:
            k = geo.key_of(s)
            if not k or k in _STOPCAP or all(w in _STOPCAP for w in k.split()) or len(k) < 4: continue
            common = (k in G.common or k in geo.GIVEN_NAMES) and " " not in k
            refs = G.idx.get(k) or []
            if cc and not big_only:
                st = next((ref for kind, ref in refs if kind == "admin1" and str(ref).startswith(cc + ".")), None) or G.a1_by_name.get((cc, k))
                if st and cc == "US" and a1s: st = None if k not in _us_states() else st
                if st:          # "Victoria" from an Australian outlet is the state; "Florida" is never a town
                    if not best: best = {"name": None, "cc": cc, "a1": st, "level": "state", "how": "text_in_country"}
                    continue
            if any(kind == "demonym" for kind, _ in refs): continue
            if any(kind == "country" for kind, _ in refs) and not ((home or {}).get("mode") == "local" and a1s): continue
            if title_case and " " not in k:
                pre = (text or "")[max(0, m.start() - 6):m.start()].lower()
                if not re.search(r"\b(in|at|near|of|from)\s+$", pre): continue
            if big_only:
                if common: continue
                L = cities(s)
                h = _unique([x for x in L if not x["alt"]])
                if h and int(h["pop"] or 0) >= 500000: return dict(h, level="city", how="text_city")
                continue
            if common and not (a1s and any(int(x["pop"] or 0) >= 20000 for a in a1s for x in cities(s, cc, a))): continue
            if a1s:
                L = [x for a in a1s for x in cities(s, cc, a)]
                L.sort(key=lambda x: (x["a1"] != a1s[0], -int(x["pop"] or 0)))
                h = L[0] if len(L) == 1 else (_unique([x for x in L if x["a1"] == a1s[0]]) or _unique(sorted(L, key=lambda x: -int(x["pop"] or 0))))
                if h: return dict(h, level="city", how="text_in_state")
            elif cc:
                L = cities(s, cc)
                h = _unique(L)
                if h and len({x["a1"] for x in L}) > 1 and int(h["pop"] or 0) < 100000: h = None   # Auburn NSW vs Auburn SA: not guessed
                if h and (int(h["pop"] or 0) >= 1000 or len(cities(s)) == 1): return dict(h, level="city", how="text_in_country")
            break
    return best

_RANK = {"city": 4, "county": 3, "state": 2, "country": 1}

def _consistent(a, b):
    """a (more specific) sits inside b."""
    if not b: return True
    if b.get("cc") and a.get("cc") != b.get("cc"): return False
    if b.get("level") in ("state", "region") and b.get("a1") and a.get("a1") and a["a1"] != b["a1"]: return False
    return True

_DOT_ST = {"N.Y": "NY", "N.J": "NJ", "N.C": "NC", "N.D": "ND", "N.H": "NH", "N.M": "NM", "S.C": "SC", "S.D": "SD", "R.I": "RI", "D.C": "DC", "W.VA": "WV"}
_DOTTED = re.compile(r"(,\s*)(N\.\s?Y|N\.\s?J|N\.\s?C|N\.\s?D|N\.\s?H|N\.\s?M|S\.\s?C|S\.\s?D|R\.\s?I|D\.\s?C|W\.\s?Va)\.?(?=[\s,;:)\-\u2014\u2013]|$)")

def norm_places(text):
    """AP state abbreviations after a comma ("Rochester, N.Y." / "Charleston, W.Va.") -> postal codes the gazetteer reads ("Rochester, NY")."""
    return _DOTTED.sub(lambda m: m.group(1) + _DOT_ST[re.sub(r"[\s]", "", m.group(2)).upper()], text or "")

def _caps_title(name):
    """ROCHESTER -> Rochester, ST. LOUIS -> St. Louis, O'FALLON -> O'Fallon."""
    out = []
    for w in (name or "").split():
        w = w.title() if w.isupper() or w.islower() else w
        w = re.sub(r"(?<=')([a-z])", lambda m: m.group(1).upper(), w) if re.match(r"^[A-Z]'", w) else w
        out.append(w)
    return " ".join(out)

def from_dateline(text, home=None):
    """Place named by a dateline in the text ("ROCHESTER, N.Y., Dec. 4, 2026 /PRNewswire/ --", "WASHINGTON (AP) --"), through the same
    gazetteer rules as every other text place (a state must match, a bare city must be a 500k+ city or unique)."""
    try:
        import press_release as PR
        dl = PR.dateline(text)
    except Exception:
        dl = ""
    if not dl: return None
    t = norm_places(re.sub(r"[A-Za-z][A-Za-z'\u2019.\- ]+", lambda m: _caps_title(m.group(0)) if m.group(0).isupper() or sum(c.isupper() for c in m.group(0)) > 1 else m.group(0), dl))
    hit = _city_state(t, home)
    if hit: return dict(hit, how="dateline")
    if "," not in t:
        L = cities(t)
        h = _unique([x for x in L if not x["alt"]])
        if h and (int(h["pop"] or 0) >= 500000 or (h["cc"] == "US" and int(h["pop"] or 0) >= 100000)): return dict(h, level="city", how="dateline")
        return None
    city, reg = [x.strip() for x in t.split(",", 1)]
    st = _us_states().get(geo.key_of(reg))
    if st:
        h = _unique(cities(city, "US", st))
        if h: return dict(h, level="city", how="dateline")
        return {"name": None, "cc": "US", "a1": st, "level": "state", "how": "dateline"}
    try:
        for cc in {x["cc"] for x in cities(city)}:
            nm = country_name(cc)
            if geo.key_of(nm) == geo.key_of(reg) or geo.key_of(reg) in (geo.key_of(nm), geo.key_of(admin_name_for(cc, reg))):
                h = _unique(cities(city, cc))
                if h: return dict(h, level="city", how="dateline")
    except Exception:
        pass
    return None

def admin_name_for(cc, name):
    try:
        for a1, a in geo.gaz().admin1.items():
            if a1.startswith(cc + ".") and geo.key_of(a.get("name") or "") == geo.key_of(name): return a.get("name") or ""
    except Exception:
        pass
    return ""

def from_text(text, home=None):
    text = norm_places(text)
    hit = _from_text(text, home)
    side = _georgia(disambiguate(text or "", home), home)
    if side == "GE" and (not hit or (hit.get("cc") == "US" and hit.get("a1") in ("US.GA", None)) or (hit["level"] == "country" and hit.get("cc") != "GE")):
        return {"name": None, "cc": "GE", "a1": None, "level": "country", "how": "text_georgia"}
    if side == "US" and hit and hit.get("cc") == "GE":
        return {"name": None, "cc": "US", "a1": "US.GA", "level": "state", "how": "text_georgia"}
    if side == "US" and not hit and re.search(r"\bGeorgia\b", text or ""):
        return {"name": None, "cc": "US", "a1": "US.GA", "level": "state", "how": "text_georgia"}
    return hit

def _same_big_city(ex, t):
    try:
        big = _scan(t, None, big_only=True)
        return bool(big and big.get("cc") == ex.get("cc") and str(big.get("name") or "").lower() == str(ex.get("name") or "").lower())
    except Exception:
        return False

def _from_text(text, home=None):
    if not (text or "").strip(): return None
    cs = _city_state(text, home)
    t = _prep(text, home)
    if cs and cs["level"] == "city": return cs
    ex = _extract(t, home)
    # an outlet in one country, a far-away town of the same name (Warrenton, South Africa for a Virginia station): only if the text names that country
    if ex and home and home.get("cc") and ex["cc"] != home["cc"] and ex["level"] == "city" and home.get("mode") in ("local", "state"):
        if ex["cc"] not in _named_ccs(t) and not _same_big_city(ex, t): ex = None     # Dec 5 2026: "Russia pummels Kyiv" from a Detroit station is Kyiv (a 500k+ city with no rival), not Detroit
    if ex and ex["level"] == "city" and home and home.get("mode") in ("local", "state") and ex["cc"] == home.get("cc") and ex.get("a1") != home.get("a1"):
        # "Woodstock" from a Georgia station resolved to another state's town: the in-state town wins unless the text names that state
        named_st = {a.get("a1") for a in _states_named(t)}
        if ex.get("a1") not in named_st and ex.get("a1") not in (home.get("a1s") or []):
            alt = _scan(t, home)
            if alt and alt["level"] == "city": ex = alt
            elif int((cities(ex.get("name") or "", ex["cc"], ex.get("a1")) or [{"pop": 0}])[0]["pop"] or 0) < 100000: ex = None
    if re.search(r"\bWashington State\b|\bstate of Washington\b", t) and (not ex or ex.get("a1") == "US.DC" or ex["level"] in ("country", "state")):
        sc0 = _scan(t, {"cc": "US", "a1s": ["US.WA"], "mode": "state"})
        ex = sc0 if sc0 and sc0["level"] == "city" else {"name": None, "cc": "US", "a1": "US.WA", "level": "state", "how": "text"}
    if ex and ex["level"] == "city": return ex
    co = _county(t, home)
    if co and _consistent(co, cs or ex): return co
    sc = _scan(t, home) if home and home.get("mode") in ("local", "state", "country") else None
    big = _scan(t, None, big_only=True)
    anchor = cs or ex
    for c in (sc if sc and sc["level"] == "city" else None, big, co):
        if c and _consistent(c, anchor):
            if c is big and home and home.get("cc") and big["cc"] != home["cc"] and anchor is None and big["cc"] not in _named_ccs(t) and home.get("mode") == "local":
                continue
            return c
    if anchor: return anchor
    if sc: return sc
    for rx, lab in _REGION:
        if rx.search(t):
            nm, cc, a1 = (lab.split("|") + [None, None])[:3]
            return {"name": nm, "cc": cc, "a1": a1, "level": "region", "how": "region"}
    return None

def _states_named(t):
    try: return [a for a in (geo.extract(t).get("acc") or []) if a.get("level") == "state"]
    except Exception: return []

# ------------------------------------------------------------------ structured feed places
_US_TAIL = re.compile(r",\s*([A-Z]{2})$")
def from_field(loc, title="", src=""):
    loc = re.sub(r"\s+", " ", (loc or "")).strip(" ,;")
    if not loc or re.match(r"^(?:location pending|global|unknown|not listed)$", loc, re.I): return None
    if ";" in loc or src == "weather.gov":
        try: lab = geo.place_label(title or "", loc)
        except Exception: lab = ""
        if lab:
            return lab if re.search(r"\bUSA$", lab) else lab + ", USA"
        return None
    m = _US_TAIL.search(loc)
    if m and m.group(1) in geo.US_POSTAL or m and m.group(1) == "DC":
        return loc + ", USA"
    sts = _us_states()
    tail = loc.rsplit(",", 1)[-1].strip()
    k = geo.key_of(tail)
    if k in ("washington",) and "Seattle" in loc:
        return re.sub(r",\s*Washington$", ", WA, USA", loc)
    if k in sts and len(k) > 3 and k not in ("georgia",):
        return loc + ", USA"
    if k == "georgia" and re.search(r"\b(?:Atlanta|Savannah|Macon|Augusta|Athens|Columbus)\b", loc): return loc + ", USA"
    if k in ("england", "scotland", "wales", "northern ireland"):
        return loc + ", United Kingdom"
    if k in ("alaska", "hawaii", "puerto rico") and "USA" not in loc:
        return loc + ", USA"
    return loc


# ------------------------------------------------------------------ national figures / institutions (Matt t108u)
# A named leader or seat of government locates the story even when the text names no city, and it blocks
# a publisher-country fallback (NZ Herald carrying a White House story must not become "New Zealand").
_US_FED = re.compile(
    r"\bWhite House\b|\bOval Office\b|\bCapitol Hill\b|\bU\.?S\.?\s+Capitol\b|\bPentagon\b"
    r"|\bCamp David\b|\bAir Force One\b|\bSecret Service\b|\bFBI\b|\bFEMA\b|\bCongress\b"
    r"|\bKamala Harris\b|\bDepartment of (?:Defense|Justice|State|Homeland Security)\b"
    r"|\bSupreme Court\b|\bSCOTUS\b",
    re.I)
# Proper names: capital T/B/O (or ALL CAPS), so a lowercase verb "trump" is not a place cue.
_US_FED_NAME = re.compile(
    r"(?<![A-Za-z])(?:Melania\s+)?(?:Donald\s+)?(?:President\s+)?Trump\b"
    r"|(?<![A-Za-z])(?:Joe\s+)?Biden\b|(?<![A-Za-z])(?:Barack\s+)?Obama\b"
    r"|(?<![A-Za-z])(?:MELANIA\s+)?(?:DONALD\s+)?TRUMP\b|(?<![A-Za-z])(?:JOE\s+)?BIDEN\b|(?<![A-Za-z])(?:BARACK\s+)?OBAMA\b")
_NATION = [
    (_US_FED, "US", "US.DC", "Washington"),
    (re.compile(r"\bKremlin\b|\bVladimir\s+Putin\b|(?<![A-Za-z])Putin\b"), "RU", None, "Moscow"),
    (re.compile(r"\bDowning Street\b|\b10\s+Downing\b|\bNo\.?\s*10\b|\bBuckingham Palace\b", re.I), "GB", "GB.ENG", "London"),
    (re.compile(r"\b[EÉ]lys[eé]e\b|\bPresident\s+Macron\b|\bEmmanuel\s+Macron\b", re.I), "FR", None, "Paris"),
]
_WORLD_ORG = re.compile(r"\bNATO\b|\bUnited Nations\b|\bU\.N\.\b|\bthe WHO\b|\bWorld Health Organization\b|\bInternational Criminal Court\b|\bthe IMF\b|\bWorld Bank\b|\bG20\b|\bG7\b")

# Dec 4 2026 (Matt t527u/t528u): "Polish public health institute restricts IT access" names Poland. A demonym directly in front of a state body or
# institution ("Polish ministry", "Ukrainian police") is the country; "Chinese-speaking hackers" or "Russian hackers" are not.
_DEMO_INST = re.compile(
    r"(?<![A-Za-z])([A-Z][a-z]+)\s+(?:public\s+health\s+(?:institute|agency|authority|service|ministry)|health\s+ministry|ministry|government|parliament|police|"
    r"armed\s+forces|army|navy|air\s+force|military|authorities|national\s+(?:police|guard|bank|assembly)|central\s+bank|supreme\s+court|"
    r"constitutional\s+court|prime\s+minister|president|foreign\s+ministry|interior\s+ministry|defen[cs]e\s+ministry|embassy|capital|"
    r"institute\s+of|data\s+protection\s+authority|tax\s+authority|customs|border\s+guard|coast\s+guard|"
    # Dec 5 2026 (Matt 4:16 AM ET: "Fire breaks out in Chinese traffic tunnel, killing 22" sat in Winnipeg because the feed was a Winnipeg paper's): a demonym in front of
    # a place or piece of infrastructure ("Chinese traffic tunnel", "Indian highway", "Turkish province") is that country, and wins over the outlet's home.
    r"(?:[a-z]+\s+)?(?:tunnel|bridge|highway|expressway|motorway|railway|province|city|village|town|port|airport|mine|factory|refinery|dam|"
    r"coast|border|school|hospital|prison|market|stadium|embassy|capital|territory|region|island|waters|airspace)s?)\b")
_DEMO_SKIP = {"Chinese-speaking", "Russian-speaking", "English", "French-speaking"}
_US_MIL = re.compile(r"\bDepartment of the (?:Air Force|Army|Navy)\b|\bU\.?S\.?\s+(?:Air Force|Army|Navy|Marine Corps|Space Force|Coast Guard)\b|\bSpace Force\b|\bMarine Corps\b")

def _demonym_cue(text):
    if _US_MIL.search(text or ""):
        return "US"
    for m in _DEMO_INST.finditer(text or ""):
        refs = geo.gaz().idx.get(geo.key_of(m.group(1))) or []
        ccs = {r for kind, r in refs if kind == "demonym"}
        if len(ccs) == 1:
            return next(iter(ccs))
    return None

_IN_COUNTRY = re.compile(r"\b(?:in|across|inside|throughout|near)\s+(?:(?:central|northern|southern|eastern|western|north|south|east|west|northeastern|northwestern|southeastern|southwestern)\s+)?"
                         r"(?:the\s+)?([A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+)?)\b")

def _in_country_cue(title):
    """Dec 5 2026 (Matt t602u): "...dawn of terror in Ukraine" / "...in central Nigeria" names the country where it happened (headline only, one country)."""
    for m in _IN_COUNTRY.finditer(title or ""):
        name = m.group(1)
        for cand in (name, name.split()[0]):
            refs = geo.gaz().idx.get(geo.key_of(cand)) or []
            ccs = {r for kind, r in refs if kind == "country"}
            kinds = {kind for kind, r in refs}
            if len(ccs) == 1 and kinds <= {"country", "demonym", "city", "cityalt"}:
                return next(iter(ccs))
    return None

def _nation_cue(title, summary=""):
    """A locate-style country/city hit from a well-known figure or institution, or None."""
    text = "%s %s" % (title or "", summary or "")
    try:
        import location_tags as _LT
        us_cue = bool(_LT._US_CUE_RX.search(text))      # ICE / DHS / FBI / "Seguridad Nacional" ...
    except Exception:
        us_cue = False
    if not (_US_FED.search(text) or _US_FED_NAME.search(title or "") or _US_FED_NAME.search(summary or "")) and us_cue:
        return {"cc": "US", "a1": None, "city": None, "how": "cue", "level": "country"}      # ICE / FBI / DHS: the country, not Washington
    if _US_FED.search(text) or _US_FED_NAME.search(title or "") or _US_FED_NAME.search(summary or ""):
        return {"cc": "US", "a1": "US.DC", "city": "Washington", "how": "cue", "level": "city"}
    for rx, cc, a1, city in _NATION[1:]:
        if rx.search(text):
            return {"cc": cc, "a1": a1, "city": city, "how": "cue", "level": "city" if city else "country"}
    dcc = _demonym_cue(text) or _in_country_cue(title)
    if dcc:
        return {"cc": dcc, "a1": None, "city": None, "how": "cue", "level": "country"}
    return None

def _skip_source_home(title, summary, home):
    """Do not inherit the outlet's market/country when the story is clearly about somewhere else."""
    if not home or home.get("mode") not in ("local", "state", "country"):
        return False
    cue = _nation_cue(title, summary)
    if cue and cue.get("cc") and cue["cc"] != home.get("cc"):
        return True
    if cue and home.get("mode") in ("local", "state") and cue.get("cc") == "US" and cue.get("a1") == "US.DC":
        return True   # a Seattle station carrying a White House story is not "Seattle"
    text = "%s %s" % (title or "", summary or "")
    if _WORLD_ORG.search(text):
        return True
    return False

# ------------------------------------------------------------------ public

def _city_alts(name):
    """Gazetteer name plus known alternate spellings for one city (Zaporizhzhia / Zaporizhzhya)."""
    if not name:
        return []
    G = geo.gaz()
    recs = G.idx.get(geo.key_of(name)) or []
    out = [name]
    for kind, ref in recs:
        if kind not in ("city", "cityalt"):
            continue
        try:
            row = G.cities[ref]
        except Exception:
            continue
        out.append(row[0])
        if len(row) > 8 and row[8]:
            out.extend(row[8])
        break
    # unique, keep order
    seen, uniq = set(), []
    for a in out:
        k = (a or "").lower()
        if a and k not in seen:
            seen.add(k); uniq.append(a)
    return uniq


# Official modern spellings that should win over a dated gazetteer canonical
# (Zaporizhzhya) or a dated headline form (Kiev). Keys are lowercased aliases.
_PREF_SPELL = {
    "kiev": "Kyiv", "kyiv": "Kyiv",
    "zaporizhzhya": "Zaporizhzhia", "zaporizhia": "Zaporizhzhia", "zaporizhzhia": "Zaporizhzhia",
    "odessa": "Odesa", "odesa": "Odesa",
    "lvov": "Lviv", "lviv": "Lviv",
    "kharkov": "Kharkiv", "kharkiv": "Kharkiv",
    "chernobyl": "Chornobyl", "chornobyl": "Chornobyl",
}

def headline_spell(name, *texts):
    """Prefer the official modern spelling of a place when the story names it.

    Matt t127u: a headline that says Zaporizhzhia must not be retagged #Zaporizhzhya
    (the gazetteer's canonical). Dated headline forms such as Kiev still normalize
    to Kyiv, which is the official modern name.
    """
    if not name:
        return name
    text = " ".join(t for t in texts if t) or ""
    aliases = _city_alts(name) or [name]
    pref = None
    for a in [name] + aliases:
        hit = _PREF_SPELL.get((a or "").lower())
        if hit:
            pref = hit
            break
    if not pref:
        # No official override: keep the gazetteer name (don't copy a dated alias
        # from the headline over a modern canonical such as Kyiv).
        return name
    hay = text + " " + name
    if any(re.search(r"\b" + re.escape(a) + r"\b", hay, re.I) for a in aliases + [name, pref] if a):
        return pref
    return name

def locate(title, summary="", loc="", src="", lat=None, lon=None):
    """-> {'label': str|None, 'lat', 'lon', 'how'}. label None means no place found ("Not listed")."""
    home = source_home(src)
    fl = from_field(loc, title, src)
    if fl:
        return {"label": fl[:200], "lat": None, "lon": None, "how": "feed"}
    try:   # "the other two men are from Australia and the Dominican Republic" names where people come from, not where it happened
        import location_tags as _LT
        title, summary = _LT.strip_origin(title), _LT.strip_origin(summary)
    except Exception:
        pass
    hit = from_text(title, home)
    if not hit or hit["level"] in ("state", "country", "region"):
        dl = from_dateline(" ".join([title or "", summary or ""]), home)      # Dec 4 2026 (Matt t527u/t528u): "ROCHESTER, N.Y., Dec. 4, 2026 /PRNewswire/ --"
        if dl and dl["level"] in ("city", "state", "country") and (not hit or (_RANK.get(dl["level"], 0) > _RANK.get(hit["level"], 0) and _consistent(dl, hit))):
            hit = dl
    if not hit or hit["level"] in ("state", "country", "region"):
        s = re.sub(r"\s+", " ", re.sub(r"^WHAT:\s*", "", summary or "")).strip()[:1600]
        h2 = from_text(s, home) if s else None
        if h2 and (not hit or (_RANK.get(h2["level"], 0) > _RANK.get(hit["level"], 0) and _consistent(h2, hit))):
            hit = h2 if hit else h2
        elif h2 and not hit:
            hit = h2
    if hit:
        if hit["level"] == "region": return {"label": hit["name"], "lat": None, "lon": None, "how": "region"}
        if hit["level"] == "city": lab = label(headline_spell(hit["name"], title, summary), hit.get("a1"), hit["cc"])
        elif hit["level"] == "county": lab = label(hit["name"], hit.get("a1"), "US")
        elif hit["level"] == "state": lab = label(None, hit.get("a1"), hit["cc"])
        else: lab = label(None, None, hit["cc"])
        precise = hit["level"] in ("city", "county")
        return {"label": lab, "lat": hit.get("lat") if precise else None, "lon": hit.get("lon") if precise else None, "how": hit.get("how")}
    cue = _nation_cue(title, summary)
    if cue:
        lab = label(cue.get("city"), cue.get("a1"), cue["cc"])
        return {"label": lab, "lat": None, "lon": None, "how": "cue"}
    if not _skip_source_home(title, summary, home):
        if home.get("mode") == "local":
            return {"label": label(home["city"], home["a1"], home["cc"]), "lat": None, "lon": None, "how": "source"}
        if home.get("mode") == "state":
            return {"label": label(None, home["a1"], home["cc"]), "lat": None, "lon": None, "how": "source"}
        if home.get("mode") == "country":
            return {"label": label(None, None, home["cc"]), "lat": None, "lon": None, "how": "source"}
    if _GLOBAL.search(title or ""):
        return {"label": "Global", "lat": None, "lon": None, "how": "global"}
    return {"label": None, "lat": None, "lon": None, "how": "none"}

def locate_headline_first(title, summary, src):
    """The headline is the strongest evidence of where a story happened: try it alone before the body (a body that repeats the outlet's own place,
    "Bangladesh - via Dhaka Tribune", must not win over "...in central Nigerian villages"). Same shape as locate()."""
    g = locate(title or "", "", "", src or "")
    if g and g.get("label") and g.get("how") not in ("source", "feed", "none", "global"):
        return g
    return locate(title or "", summary or "", "", src or "")

def is_home_label(loc, src):
    """True when loc is exactly the place label of the outlet's own home market (Winnipeg Free Press -> "Winnipeg, Manitoba, Canada").
    A stored place equal to the outlet's home is a fallback, not evidence of where the story happened (Dec 5 2026, Matt t602u)."""
    try:
        home = source_home(src)
        if not home or not loc: return False
        m = home.get("mode")
        if m == "local": lab = label(home["city"], home["a1"], home["cc"])
        elif m == "state": lab = label(None, home["a1"], home["cc"])
        elif m == "country": lab = label(None, None, home["cc"])
        else: return False
        return geo.key_of(lab) == geo.key_of(loc)
    except Exception:
        return False

_IODA_TITLE = re.compile(r"^\s*(.+?):\s*internet outage\b", re.I)
_FIXROW = {}

def _centroid(label):
    try:
        import signal_place as _SP
        h = _SP._from_text(label)
        if h and h.get("lat") is not None and h.get("lon") is not None:
            return round(float(h["lat"]), 4), round(float(h["lon"]), 4)
    except Exception:
        pass
    return None, None

def fix_row_place(title, loc, src, memo_only=False):
    """Dec 5 2026 (Matt t602u): last publish-time place check for one map row. Returns (label, lat, lon) when the row's place is wrong, else None.
      1. A non-geocodable feed whose title leads with its own place ("Guam: internet outage ... (IODA)") is pinned to THAT place, never to a
         same-name or merged-cluster place elsewhere (it sat on Ismailia, Egypt).
      2. A place that is only the outlet's home market (Semana Colombia -> Colombia) yields to the country the headline names ("... in Ukraine").
    Cheap and memoized; never raises."""
    key = (title, loc, src)
    if key in _FIXROW:
        return _FIXROW[key]
    if memo_only:       # Dec 5 2026 (t620u): a request thread never pays the cold gazetteer load; the boot warm fills the memo
        return None
    out = None
    try:
        m = _IODA_TITLE.match(title or "")
        if m and re.search(r"ioda", "%s %s" % (src, title), re.I):
            place = m.group(1).strip()
            pk = geo.key_of(place.split(",")[-1].strip()); lk = geo.key_of((loc or "").split(",")[-1].strip())
            if place and (not loc or (pk != lk and geo.key_of(place) not in geo.key_of(loc or "") and geo.key_of(loc or "") not in geo.key_of(place))):
                la, lo = _centroid(place)
                if la is not None:
                    out = (place, la, lo)
        elif loc and src and is_home_label(loc, src):
            g = locate_headline_first(title or "", "", src)
            if g and g.get("label") and g.get("how") not in ("source", "feed", "none", "global") and g["label"] != loc:
                la, lo = g.get("lat"), g.get("lon")
                if la is None or lo is None:
                    la, lo = _centroid(g["label"])
                if la is not None:
                    out = (g["label"], la, lo)
    except Exception:
        out = None
    if len(_FIXROW) > 20000:
        _FIXROW.clear()
    _FIXROW[key] = out
    return out

def display(loc, title=""):
    """What the Wire shows for a row's place: the stored label, else "Global" for a worldwide story, else "Not listed"."""
    loc = (loc or "").strip()
    if loc: return loc
    return "Global" if _GLOBAL.search(title or "") else "Not listed"

# ------------------------------------------------------------------ Post on X hashtags for hub stories (Matt t95u-t121u)
# Deterministic, zero-cost: exactly 5 legal tags. Single words by default; two-word
# CamelCase only when x_tag_guard.COMPOUND_ALLOW lists them. Never 3+ word joins, never >18 chars.
import x_tag_guard as XG
import war_cue as _WAR

_SPECIFIC = [(re.compile(p, re.I), t) for p, t in (
    (r"\broad[- ]rage\b", "Rage"), (r"\bmass shooting\b", "Shooting"), (r"\bshoot(?:ing|ings|out)?\b|\bshot\b|\bgunfire\b|\bgunman\b", "Shooting"),
    (r"\bdogs?\b|\bpit ?bulls?\b|\bpupp(?:y|ies)\b|\bchihuahua\b|\banimal", "Animals"), (r"\bstabb(?:ing|ed)\b", "Stabbing"), (r"\bhomicide\b", "Homicide"), (r"\bmurder", "Murder"), (r"\bhit[- ]and[- ]run\b", "Crash"),
    (r"\bpedestrian\b", "Pedestrian"), (r"\bamber alert\b", "Amber"), (r"\bmissing\b", "Missing"),
    (r"\bkidnap", "Kidnap"), (r"\bassault", "Assault"), (r"\brobber(?:y|ies)|\brobbed\b", "Robbery"), (r"\bburglar", "Burglary"),
    (r"\bdrug|\bfentanyl|\boverdose", "Drugs"), (r"\bICE\b|\bimmigration\b", "Immigration"), (r"\bmanhunt\b|\bwanted\b", "Manhunt"),
    (r"\bcrash(?:es|ed)?\b|\bcollision\b|\bwreck\b", "Crash"), (r"\bDUI\b|\bdrunk(?:en)? driv", "DUI"),
    (r"\btsunami\b", "Tsunami"), (r"\bearthquake|\bquake\b|^M \d", "Earthquake"), (r"\baftershock", "Aftershock"), (r"\bvolcan", "Volcano"),
    (r"\bwildfire|\bbushfire|\bbrush fire\b", "Wildfire"), (r"\bhouse fire\b|\bhome fire\b|\bapartment fire\b|\bgarage fire\b|(?<!Ring of )\bfire\b", "Fire"),
    (r"\bexplosion|\bexplode", "Explosion"), (r"\bflood", "Flood"), (r"\btornado", "Tornado"),
    (r"\bhurricane", "Hurricane"), (r"\btyphoon", "Typhoon"), (r"\bblizzard|\bsnow", "Storm"), (r"\bstorm", "Storm"),
    (r"\bheat ?wave|\bextreme heat\b", "Heatwave"), (r"\boutage|\bpower cut|\bblackout\b", "PowerOutage"), (r"\bransomware\b", "Ransomware"),
    (r"\bdata breach\b|\bbreach\b", "DataBreach"), (r"\bzero[- ]day\b", "Exploit"), (r"\bCVE-\d{4}-\d+", "CVE"), (r"\bcyberattack|\bcyber attack|\bhack", "CyberAttack"),
    (r"\bphishing\b", "Phishing"), (r"\bmalware\b", "Malware"), (r"\bexploit", "Exploit"), (r"\bflaws?\b", "Flaws"), (r"\bservers?\b", "Servers"),
    (r"\bmissile", "Missile"), (r"\bdrone", "Drones"), (r"\bairstrike", "Airstrike"),
    (r"\bmeasles\b", "Measles"), (r"\boutbreak\b", "Outbreak"), (r"\bbird flu\b|\bH5N1\b", "H5N1"), (r"\bevacuat", "Evacuation"),
    (r"\barrest(?:ed|s)?\b", "Arrest"), (r"\bcharged\b|\bcharges\b", "Charges"), (r"\bpolice\b|\bdeputies\b|\btroopers?\b|\bsheriff", "Police"),
    (r"\bstole\b|\bstolen\b|\btheft\b|\bthieves\b", "Theft"),
    (r"\bcoroner\b", "Coroner"), (r"\bcourt\b|\btrial\b|\bguilty\b|\bsentenc", "Court"), (r"\bprotest", "Protest"), (r"\bHouthi", "Houthis"),
    (r"\bHamas\b", "Hamas"), (r"\bHezbollah\b", "Hezbollah"), (r"\bCISA\b", "CISA"), (r"\bFBI\b", "FBI"), (r"\bNWS\b|\bNational Weather Service\b", "NWS"),
    (r"\bmetro\b|\btrain\b|\brail", "Transit"), (r"\bstrait of hormuz\b", "Hormuz"),
    (r"\bactive shooter\b", "ActiveShooter"), (r"\bflash flood\b", "FlashFlood"),
    (r"\bRejetto\b", "Rejetto"), (r"\bHFS\b", "HFS"), (r"\bhackers\b", "Hackers"),
    (r"\bcybersecurity\b|\bcyber security\b", "Cybersecurity"),
)]
_TOPIC = {"crime": ["Crime", "Police", "Safety"], "wreck": ["Crash", "Traffic", "Safety"],
          "quake": ["Earthquake", "Seismic", "Quake"], "weather": ["Weather", "Storm", "SevereWeather"],
          "hazard": ["Emergency", "Safety", "Hazard"], "conflict": ["Conflict", "Security", "War"],
          "politics": ["Politics", "Policy", "Government"], "disease": ["Health", "Outbreak", "Disease"],
          "cyber": ["Cybersecurity", "Security", "Cyber"], "infra": ["PowerOutage", "Power", "Outage"],
          "unrest": ["Protest", "Unrest", "Politics"], "space": ["SpaceWeather", "Solar", "Space"],
          "deaths": ["Obituary", "RIP", "Tribute"], "other": ["Safety", "News", "Community"],
          "patents": ["Patent", "Innovation", "Technology"], "markets": ["Finance", "Markets", "Economy"],
          "uap": ["UFO", "UAP", "Aviation"], "faith": ["Religion", "Faith", "Church"],
          "scandal": ["Scandal", "Investigation", "Probe"], "people": ["People", "Profile", "News"]}
_BEAT = {"Shooting": "crime", "Stabbing": "crime", "Homicide": "crime", "Murder": "crime", "Assault": "crime",
         "Robbery": "crime", "Theft": "crime", "Burglary": "crime", "Kidnap": "crime", "Arrest": "crime", "Manhunt": "crime", "Drugs": "crime",
         "Amber": "crime", "Coroner": "crime", "Charges": "crime", "Crash": "wreck", "DUI": "wreck",
         "Rage": "crime", "Pedestrian": "wreck", "Fire": "hazard", "Explosion": "hazard", "Wildfire": "weather", "Flood": "weather",
         "Tornado": "weather", "Hurricane": "weather", "Storm": "weather", "Earthquake": "quake", "Tsunami": "quake",
         "Ransomware": "cyber", "DataBreach": "cyber", "CyberAttack": "cyber", "Missile": "conflict", "Airstrike": "conflict",
         "Measles": "disease", "Outbreak": "disease", "PowerOutage": "infra", "Hackers": "cyber", "Exploit": "cyber",
         "Rejetto": "cyber", "HFS": "cyber", "CISA": "cyber", "Malware": "cyber", "Cybersecurity": "cyber"}
_BAN = {"blackoutnetwork", "worldnews", "global", "world"}
_WEAK = {"check", "point", "target", "flags", "flag", "two", "with", "before", "after", "wows", "cuts", "person", "people", "officials", "official", "area", "side", "east", "west", "north", "south", "man", "woman", "men", "women", "someone", "anyone", "today", "tonight", "family"}

def location_tags(label_text):
    """'Indianapolis, IN, USA' -> ['Indianapolis', 'Indiana']; 'Delhi, India' -> ['Delhi', 'India']."""
    lab = (label_text or "").strip()
    if not lab or lab in ("Not listed", "Global"): return []
    parts = [p.strip() for p in lab.split(",") if p.strip()]
    parts = [re.sub(r"^(?:\d+\s*km\s+[NSEW]{1,3}\s+of|Offshore|Near|Off the coast of)\s+", "", p, flags=re.I) for p in parts]
    if len(parts) > 3: parts = parts[-2:]
    out = []
    # Washington, DC, USA -> Washington + DC (WashingtonDC is not on the allowlist)
    if len(parts) >= 2 and parts[-1] == "USA" and parts[-2] == "DC":
        return ["Washington", "DC"]
    if parts and parts[-1] == "USA":
        parts = parts[:-1]
        if len(parts) >= 2 and re.fullmatch(r"[A-Z]{2}", parts[-1]):
            a = geo.gaz().admin1.get("US." + parts[-1]) or {}
            parts[-1] = "DC" if parts[-1] == "DC" else (a.get("name") or parts[-1])
        if not parts:
            parts = ["USA"]
    raw_parts = [parts[0]] + ([parts[-1]] if len(parts) > 1 else [])
    for p in raw_parts:
        if re.search(r"\d", p): continue
        p = re.sub(r"^River\s+", "", p).replace("Washington State", "Washington")
        for tag in XG.explode(p):
            if tag.lower() not in _BAN and tag not in out:
                out.append(tag)
    # USA-only labels
    if not out and lab.strip() in ("USA", "US", "United States"):
        out = ["USA"]
    return out[:2]

_KICKER = re.compile(r"^(?:EXCLUSIVE|BREAKING|WATCH|LIVE|UPDATE|OPINION|ANALYSIS|VIDEO|JUST IN)\s*:\s*", re.I)
_ENT_STOP = {"the","a","an","in","on","at","to","for","of","and","or","with","from","after","before","during","as","by","over","under","into","onto","out","off","about","than","then","but","if","when","while","this","that","these","those","it","its","their","his","her","our","your","wows"}

def _headline_entities(title):
    """Proper nouns and distinctive subjects as legal single-word (or allowlisted) tags."""
    raw = _KICKER.sub("", title or "")
    raw = re.sub(r"https?://\S+", "", raw)
    raw = re.sub(r'[\"“”‘’]', "", raw)
    out = []
    def keep(tag):
        for n in XG.explode(tag):
            if n.lower() in _BAN or n.lower() in _WEAK or n.lower() in _ENT_STOP:
                continue
            if all(n.lower() != x.lower() for x in out):
                out.append(n)
    # Allowlisted two-word phrases first (White House, Los Angeles, Power Outage, …)
    for tag in XG.phrases_in(raw):
        keep(tag)
    # Capitalized runs: never join 3+ words; 2-word only if allowlisted.
    for m in re.finditer(r"\b([A-Z][a-zA-Z0-9]+(?:[’']s)?(?:\s+[A-Z][a-zA-Z0-9]+(?:[’']s)?){0,4})\b", raw):
        keep(m.group(1))
    for m in re.finditer(r"\bwith\s+(?:a|an|the)\s+([A-Za-z][A-Za-z0-9]+)\b", raw, re.I):
        w = m.group(1)
        if w.lower() not in _ENT_STOP and len(w) >= 5:
            keep(w)
    # Acronyms in the headline (CISA, HFS, FBI)
    for m in re.finditer(r"\b([A-Z]{2,5})\b", raw):
        keep(m.group(1))
    return out

def hashtags(title, summary="", cat_key="", loc_label=""):
    """Exactly 5 distinct legal tags (no '#'): location, topic, specifics. Never below 5."""
    title = title or ""; text = title + " " + re.sub(r"^WHAT:\s*", "", summary or "")
    locs = [headline_spell(x, title, summary) for x in location_tags(loc_label)]
    loc_l = {x.lower() for x in locs}
    # Matt t127u: military / war cues always win over a stored Crime category.
    if _WAR.is_war(text):
        cat_key = "conflict"
    ents = [e for e in _headline_entities(title) if e.lower() not in loc_l]
    # Agencies/acronyms in the headline (CISA, HFS, FBI) outrank generic capitalized verbs.
    acro = [e for e in ents if e.isupper() and 2 <= len(e) <= 5]
    ents = acro + [e for e in ents if e not in acro]
    specs = []
    for src in (title, text):
        for rx, tg in _SPECIFIC:
            if rx.search(src):
                for n in XG.explode(tg):
                    if n not in specs:
                        specs.append(n)
    if cat_key == "wreck" and not re.search(r"crash|collision|wreck|accident|derail|struck|hit-and-run|pedestrian|vehicle|train|metro|plane|boat|ferry", text, re.I): cat_key = "other"
    if cat_key == "conflict" and not _WAR.is_war(text) and not re.search(r"\bwar\b|airstrike|air strike|missile|military|troops|drone|Houthi|Hamas|Hezbollah|Gaza|Ukrain|Russia|Israel|Iran|ceasefire|fighting|army|rebel", text, re.I):
        cat_key = "other"
    if "Animals" in specs: specs = [tg for tg in specs if tg not in ("Murder", "Homicide", "Shooting")]
    beat = next((_BEAT[tg] for tg in specs if tg in _BEAT), None)
    own = any(_BEAT.get(tg) == cat_key for tg in specs)
    # Conflict is never overridden by a crime-beat word (killing, assault, ...).
    if beat and not own and cat_key not in ("quake", "cyber", "disease", "conflict"):
        cat_key = beat
    if _WAR.is_war(text):
        cat_key = "conflict"
        specs = _WAR.drop_crime_tags(specs)
    topic = list(_TOPIC.get(cat_key or "other") or _TOPIC["other"])
    if cat_key == "weather" and re.search(r"wildfire|bushfire|fire", text, re.I): topic = ["Wildfire", "Fire", "SevereWeather"]
    if cat_key == "quake" and re.search(r"volcan", text, re.I): topic = ["Volcano", "Earthquake", "Seismic"]
    other_ents = [e for e in ents if not (e.isupper() and 2 <= len(e) <= 5)]
    acro = [e for e in ents if e.isupper() and 2 <= len(e) <= 5]
    raw = []
    raw.extend(locs[:2])
    if topic:
        raw.append(topic[0])
    raw.extend(acro)
    raw.extend(specs)
    raw.extend(other_ents)
    raw.extend(topic[1:])
    if cat_key == "conflict" or _WAR.is_war(text):
        raw = _WAR.drop_crime_tags(raw)
        pad = ["War", "Conflict", "Security", "World", "News"]
    elif cat_key == "crime":
        pad = ["Crime", "Police", "Safety", "News", "Alert"]
    else:
        pad = ["News", "Alert", "Security", "Weather", "Safety", "World"]
    tags = [t for t in XG.pad_five(raw, pad) if t.lower() not in _WAR.ALWAYS_BAN]
    if len(tags) < 5:
        tags = XG.pad_five(tags, [p for p in pad if p.lower() not in _WAR.ALWAYS_BAN])
    return tags


def x_intent(cid, headline, tags, site="https://blackout.network"):
    """x.com/intent/post with text + url + 5 hashtags; the headline is trimmed (never the tags) to stay inside 280."""
    from urllib.parse import quote
    url = f"{site}/wire/{cid}?s=x"
    h = re.sub(r"\s+", " ", headline or "").strip()
    tag_len = sum(len(t) + 2 for t in tags)          # " #Tag" each
    budget = 280 - 24 - tag_len                       # t.co link (23) + space
    if len(h) > budget:
        cut = h[:max(8, budget - 1)]
        h = (cut.rsplit(" ", 1)[0] if " " in cut else cut).rstrip(",;:-—– ") + "…"
    href = f"https://x.com/intent/post?text={quote(h, safe='')}&url={quote(url, safe='')}"
    if tags: href += "&hashtags=" + quote(",".join(tags), safe=",")
    return href
