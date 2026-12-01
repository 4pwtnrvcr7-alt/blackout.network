"""Cloud wire hub sources (preview, Nov 30 2026). Public feeds only: official agency APIs/feeds and publishers' own RSS.
No Telegram, Google News, YouTube, social networks or anything behind a login or a rate-limited API.
kind: nws | usgs | gdacs | seattle | ukflood | rss.  every: seconds between polls (per source).
official: agency source (headline passes without a threat word; still filtered for routine/minor alerts)."""
S = []
def _a(id, kind, url, every, cat="", official=False, name=None, region=None):
    S.append({"id": id, "kind": kind, "url": url, "every": every, "cat": cat, "official": official, "name": name or id, "region": region})

# ---- official agencies
_a("nws", "nws", "https://api.weather.gov/alerts/active?status=actual&message_type=alert", 90, "natural disaster", True, "weather.gov")
_a("usgs", "usgs", "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_hour.geojson", 60, "natural disaster", True, "earthquake.usgs.gov")
_a("gdacs", "gdacs", "https://www.gdacs.org/xml/rss.xml", 300, "natural disaster", True, "gdacs.org")
_a("cisa", "rss", "https://www.cisa.gov/cybersecurity-advisories/all.xml", 600, "cyber", True, "cisa.gov")
_a("who", "rss", "https://www.who.int/rss-feeds/news-english.xml", 900, "disease", True, "who.int")
_a("reliefweb", "rss", "https://reliefweb.int/updates/rss.xml", 300, "natural disaster", True, "reliefweb.int")
_a("ukflood", "ukflood", "https://environment.data.gov.uk/flood-monitoring/id/floods?min-severity=2", 300, "natural disaster", True, "environment.data.gov.uk")
_a("seattlefire", "seattle", "https://data.seattle.gov/resource/kzjm-xkqj.json?$order=datetime%20DESC&$limit=60", 120, "", True, "Seattle Fire Department")
_a("nswrfs", "rss", "https://www.rfs.nsw.gov.au/feeds/majorIncidents.xml", 300, "natural disaster", True, "rfs.nsw.gov.au")
_a("nhc", "rss", "https://www.nhc.noaa.gov/index-at.xml", 900, "natural disaster", True, "nhc.noaa.gov")
_a("tsunami", "rss", "https://www.tsunami.gov/events/xml/PAAQAtom.xml", 300, "natural disaster", True, "tsunami.gov")
_a("un", "rss", "https://news.un.org/feed/subscribe/en/news/all/rss.xml", 600, "", False, "news.un.org")

# ---- world / national outlets (publisher RSS)
for i, (u, n) in enumerate([
    ("https://www.aljazeera.com/xml/rss/all.xml", "Al Jazeera"),
    ("https://www.theguardian.com/world/rss", "The Guardian"), ("https://www.theguardian.com/us-news/rss", "The Guardian"),
    ("https://www.theguardian.com/uk-news/rss", "The Guardian"),
    ("https://feeds.npr.org/1004/rss.xml", "NPR"), ("https://feeds.npr.org/1003/rss.xml", "NPR"),
    ("https://www.cbsnews.com/latest/rss/world", "CBS News"), ("https://www.cbsnews.com/latest/rss/us", "CBS News"),
    ("https://abcnews.go.com/abcnews/internationalheadlines", "ABC News"), ("https://abcnews.go.com/abcnews/usheadlines", "ABC News"),
    ("https://feeds.nbcnews.com/nbcnews/public/news", "NBC News"),
    ("https://moxie.foxnews.com/google-publisher/world.xml", "Fox News"), ("https://moxie.foxnews.com/google-publisher/us.xml", "Fox News"),
    ("https://rss.nytimes.com/services/xml/rss/nyt/World.xml", "The New York Times"), ("https://rss.nytimes.com/services/xml/rss/nyt/US.xml", "The New York Times"),
    ("https://rss.dw.com/rdf/rss-en-world", "DW"), ("https://www.france24.com/en/rss", "France 24"),
    ("https://www.euronews.com/rss?level=theme&name=news", "Euronews"),
    ("https://feeds.skynews.com/feeds/rss/world.xml", "Sky News"), ("https://feeds.skynews.com/feeds/rss/uk.xml", "Sky News"),
    ("https://feeds.skynews.com/feeds/rss/us.xml", "Sky News"),
    ("https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=6311", "CNA"),
    ("https://timesofindia.indiatimes.com/rssfeeds/296589292.cms", "Times of India"),
    ("https://timesofindia.indiatimes.com/rssfeeds/-2128936835.cms", "Times of India"),
    ("https://www.thehindu.com/news/national/feeder/default.rss", "The Hindu"),
    ("https://www.abc.net.au/news/feed/2942460/rss.xml", "ABC Australia"),
    ("https://www.timesofisrael.com/feed/", "The Times of Israel"), ("https://kyivindependent.com/news-archive/rss/", "The Kyiv Independent"),
    ("https://rss.upi.com/news/top_news.rss", "UPI"),
    ("https://www.straitstimes.com/news/world/rss.xml", "The Straits Times"), ("https://www.japantimes.co.jp/feed/", "The Japan Times"),
    ("https://www.dawn.com/feeds/home", "Dawn"), ("https://www.africanews.com/feed/rss", "Africanews"),
    ("https://allafrica.com/tools/headlines/rdf/latest/headlines.rdf", "AllAfrica"),
    ("https://www.rte.ie/feeds/rss/?index=/news/", "RTE"), ("https://www.rnz.co.nz/rss/national.xml", "RNZ"),
    ("https://www.stuff.co.nz/rss", "Stuff"), ("https://globalnews.ca/feed/", "Global News"),
    ("https://www.dailymail.co.uk/news/index.rss", "Daily Mail"), ("https://www.thesun.co.uk/news/feed/", "The Sun"),
    ("https://www.militarytimes.com/arc/outboundfeeds/rss/?outputType=xml", "Military Times"),
]):
    _a("news%02d" % i, "rss", u, 180, "", False, n)

# ---- US local news (crime, fires, crashes)
for i, (u, n) in enumerate([
    ("https://nypost.com/news/feed/", "New York Post"), ("https://ktla.com/news/feed/", "KTLA"),
    ("https://www.latimes.com/california/rss2.0.xml", "Los Angeles Times"),
    ("https://www.clickorlando.com/arc/outboundfeeds/rss/category/news/?outputType=xml", "WKMG ClickOrlando"),
    ("https://www.wsbtv.com/arc/outboundfeeds/rss/category/news/?outputType=xml", "WSB-TV"),
    ("https://www.nbcnewyork.com/news/local/feed/", "NBC New York"), ("https://www.nbcchicago.com/news/local/feed/", "NBC Chicago"),
    ("https://www.nbclosangeles.com/news/local/feed/", "NBC Los Angeles"), ("https://www.fox5dc.com/rss/category/news", "FOX 5 DC"),
    ("https://www.local10.com/arc/outboundfeeds/rss/category/news/?outputType=xml", "Local 10 Miami"),
    ("https://www.click2houston.com/arc/outboundfeeds/rss/category/news/?outputType=xml", "KPRC Houston"),
    ("https://www.khou.com/feeds/syndication/rss/news", "KHOU"),
]):
    _a("local%02d" % i, "rss", u, 240, "", False, n, "na")

# ---- more US local TV (publisher RSS), world national outlets
_more_local = """https://feeds.bbci.co.uk/news/world/rss.xml|BBC News
https://feeds.bbci.co.uk/news/uk/rss.xml|BBC News
https://wfla.com/news/feed/|WFLA
https://wgntv.com/news/feed/|WGN-TV
https://www.kron4.com/news/feed/|KRON4
https://fox59.com/news/feed/|FOX59
https://wreg.com/news/feed/|WREG
https://www.wkrn.com/news/feed/|WKRN
https://pix11.com/news/feed/|PIX11
https://www.kxan.com/news/feed/|KXAN
https://www.wavy.com/news/feed/|WAVY
https://fox8.com/news/feed/|FOX 8 Cleveland
https://www.wtnh.com/news/feed/|WTNH
https://www.cbs17.com/news/feed/|CBS17
https://kdvr.com/news/feed/|FOX31 Denver
https://kfor.com/news/feed/|KFOR
https://www.wpri.com/news/feed/|WPRI
https://www.wkbn.com/news/feed/|WKBN
https://www.wate.com/news/feed/|WATE
https://www.wric.com/news/feed/|WRIC
https://www.abc4.com/news/feed/|ABC4 Utah
https://www.kget.com/news/feed/|KGET
https://www.nbcwashington.com/news/local/feed/|NBC Washington
https://www.nbcphiladelphia.com/news/local/feed/|NBC Philadelphia
https://www.nbcdfw.com/news/local/feed/|NBC DFW
https://www.nbcmiami.com/news/local/feed/|NBC Miami
https://www.nbcboston.com/news/local/feed/|NBC Boston
https://www.nbcbayarea.com/news/local/feed/|NBC Bay Area
https://www.nbcsandiego.com/news/local/feed/|NBC San Diego
https://www.ksat.com/arc/outboundfeeds/rss/category/news/?outputType=xml|KSAT
https://www.clickondetroit.com/arc/outboundfeeds/rss/category/news/?outputType=xml|WDIV ClickOnDetroit
https://www.news4jax.com/arc/outboundfeeds/rss/category/news/?outputType=xml|News4JAX
https://www.wftv.com/arc/outboundfeeds/rss/category/news/?outputType=xml|WFTV
https://www.kiro7.com/arc/outboundfeeds/rss/category/news/?outputType=xml|KIRO 7
https://www.boston25news.com/arc/outboundfeeds/rss/category/news/?outputType=xml|Boston 25 News
https://www.wpxi.com/arc/outboundfeeds/rss/category/news/?outputType=xml|WPXI
https://www.whio.com/arc/outboundfeeds/rss/category/news/?outputType=xml|WHIO
https://www.fox32chicago.com/rss/category/news|FOX 32 Chicago
https://www.foxla.com/rss/category/news|FOX 11 Los Angeles
https://www.fox29.com/rss/category/news|FOX 29 Philadelphia
https://www.fox26houston.com/rss/category/news|FOX 26 Houston
https://www.fox4news.com/rss/category/news|FOX 4 Dallas
https://www.fox35orlando.com/rss/category/news|FOX 35 Orlando
https://www.fox13news.com/rss/category/news|FOX 13 Tampa Bay
https://www.fox9.com/rss/category/news|FOX 9 Minneapolis
https://www.fox10phoenix.com/rss/category/news|FOX 10 Phoenix
https://www.fox2detroit.com/rss/category/news|FOX 2 Detroit
https://www.ktvu.com/rss/category/news|KTVU
https://www.fox5atlanta.com/rss/category/news|FOX 5 Atlanta
https://www.fox13seattle.com/rss/category/news|FOX 13 Seattle
https://www.fox5ny.com/rss/category/news|FOX 5 New York
https://www.wral.com/news/rss/48/|WRAL
https://www.11alive.com/feeds/syndication/rss/news|11Alive
https://www.wfaa.com/feeds/syndication/rss/news|WFAA
https://www.kare11.com/feeds/syndication/rss/news|KARE 11
https://www.9news.com/feeds/syndication/rss/news|9NEWS Denver
https://www.wusa9.com/feeds/syndication/rss/news|WUSA9
https://www.king5.com/feeds/syndication/rss/news|KING 5
https://www.abc15.com/news.rss|ABC15 Arizona
https://www.wcpo.com/news.rss|WCPO
https://www.wxyz.com/news.rss|WXYZ
https://www.abc7news.com/feed/|ABC7 San Francisco
https://abc13.com/feed/|ABC13 Houston
https://6abc.com/feed/|6abc Philadelphia
https://abc11.com/feed/|ABC11 Raleigh-Durham"""
for i, ln in enumerate(_more_local.splitlines()):
    u, n = ln.split("|")
    _a("loc2_%02d" % i, "rss", u, 240, "", False, n, None if "bbc" in u else "na")
_more_world = """https://feeds.feedburner.com/ndtvnews-india-news|NDTV
https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml|Hindustan Times
https://newsinfo.inquirer.net/feed|Inquirer
https://punchng.com/feed/|Punch Nigeria
https://www.premiumtimesng.com/feed|Premium Times Nigeria
https://mexiconewsdaily.com/feed/|Mexico News Daily
https://www.standardmedia.co.ke/rss/headlines.php|The Standard Kenya
https://www.thejournal.ie/feed/|TheJournal.ie
https://www.scmp.com/rss/91/feed|South China Morning Post
https://www.bangkokpost.com/rss/data/topstories.xml|Bangkok Post
https://www.manilatimes.net/news/feed/|The Manila Times
https://www.voanews.com/api/zq$omekvi_|VOA
https://www.jpost.com/rss/rssfeedsheadlines.aspx|The Jerusalem Post"""
for i, ln in enumerate(_more_world.splitlines()):
    u, n = ln.split("|")
    _a("world2_%02d" % i, "rss", u, 240, "", False, n)

_more3 = """https://feeds.bbci.co.uk/news/england/rss.xml|BBC News
https://feeds.bbci.co.uk/news/scotland/rss.xml|BBC News
https://feeds.bbci.co.uk/news/wales/rss.xml|BBC News
https://feeds.bbci.co.uk/news/northern_ireland/rss.xml|BBC News
https://feeds.bbci.co.uk/news/world/asia/rss.xml|BBC News
https://feeds.bbci.co.uk/news/world/africa/rss.xml|BBC News
https://feeds.bbci.co.uk/news/world/europe/rss.xml|BBC News
https://feeds.bbci.co.uk/news/world/middle_east/rss.xml|BBC News
https://feeds.bbci.co.uk/news/world/latin_america/rss.xml|BBC News
https://www.theguardian.com/australia-news/rss|The Guardian
https://www.sbs.com.au/news/feed|SBS News
https://www.abc.net.au/news/feed/51120/rss.xml|ABC Australia
https://www.brisbanetimes.com.au/rss/feed.xml|Brisbane Times
https://www.smh.com.au/rss/national/nsw.xml|The Sydney Morning Herald
https://www.indiatoday.in/rss/1206514|India Today
https://timesofindia.indiatimes.com/rssfeeds/-2128838597.cms|Times of India
https://timesofindia.indiatimes.com/rssfeeds/-2128839596.cms|Times of India
https://timesofindia.indiatimes.com/rssfeeds/2647163.cms|Times of India
https://www.thedailystar.net/frontpage/rss.xml|The Daily Star
https://kathmandupost.com/rss|The Kathmandu Post
https://www.geo.tv/rss/1/1|Geo News
https://en.yna.co.kr/RSS/news.xml|Yonhap
https://www.rappler.com/feed/|Rappler
https://data.gmanetwork.com/gno/rss/news/feed.xml|GMA News
https://www.vanguardngr.com/feed/|Vanguard Nigeria
https://nation.africa/kenya/rss.xml|Nation Kenya
https://www.ansa.it/english/news/english_nr_rss.xml|ANSA
https://notesfrompoland.com/feed/|Notes from Poland
https://www.pravda.com.ua/eng/rss/|Ukrainska Pravda
https://www.rte.ie/feeds/rss/?index=/news/ireland/|RTE
https://www.irishtimes.com/arc/outboundfeeds/feed-irish-news/?outputType=xml|The Irish Times
https://www.thelocal.de/feeds/rss.php|The Local Germany
https://www.thelocal.fr/feeds/rss.php|The Local France
https://www.standard.co.uk/news/crime/rss|Evening Standard
https://www.express.co.uk/posts/rss/1/news|Daily Express
https://metro.co.uk/news/feed/|Metro
https://globalnews.ca/canada/feed/|Global News
https://www.citynews.ca/feed/|CityNews
https://torontosun.com/category/news/feed|Toronto Sun
https://www.nzherald.co.nz/arc/outboundfeeds/rss/section/nz/?outputType=xml|NZ Herald
https://www.1news.co.nz/arc/outboundfeeds/rss/?outputType=xml|1News
https://www.wsvn.com/feed/|WSVN
https://www.kcra.com/topstories-rss|KCRA
https://www.wesh.com/topstories-rss|WESH
https://www.wlwt.com/topstories-rss|WLWT
https://www.wmur.com/topstories-rss|WMUR
https://www.wtae.com/topstories-rss|WTAE
https://www.kmbc.com/topstories-rss|KMBC
https://www.koat.com/topstories-rss|KOAT
https://www.wdsu.com/topstories-rss|WDSU
https://www.wbaltv.com/topstories-rss|WBAL-TV
https://www.kcci.com/topstories-rss|KCCI
https://www.wisn.com/topstories-rss|WISN
https://www.ksl.com/rss/news|KSL
https://www.oregonlive.com/arc/outboundfeeds/rss/?outputType=xml|The Oregonian
https://www.al.com/arc/outboundfeeds/rss/?outputType=xml|AL.com
https://www.nj.com/arc/outboundfeeds/rss/?outputType=xml|NJ.com
https://www.cleveland.com/arc/outboundfeeds/rss/?outputType=xml|Cleveland.com
https://www.masslive.com/arc/outboundfeeds/rss/?outputType=xml|MassLive
https://www.mlive.com/arc/outboundfeeds/rss/?outputType=xml|MLive
https://www.pennlive.com/arc/outboundfeeds/rss/?outputType=xml|PennLive
https://www.syracuse.com/arc/outboundfeeds/rss/?outputType=xml|Syracuse.com
https://www.nola.com/search/?f=rss&t=article&c=news&l=50&s=start_time&sd=desc|NOLA.com
https://www.startribune.com/local/index.rss2|Star Tribune"""
for i, ln in enumerate(_more3.splitlines()):
    u, n = ln.split("|")
    _a("w3_%02d" % i, "rss", u, 240, "", False, n)
_a("emsc", "emsc", "https://www.seismicportal.eu/fdsnws/event/1/query?limit=60&minmag=3.5&format=json", 180, "natural disaster", True, "seismicportal.eu")

# ---- cyber
for i, (u, n) in enumerate([
    ("https://www.bleepingcomputer.com/feed/", "BleepingComputer"), ("https://feeds.feedburner.com/TheHackersNews", "The Hacker News"),
    ("https://www.securityweek.com/feed/", "SecurityWeek"), ("https://therecord.media/feed", "The Record"),
]):
    _a("cyber%02d" % i, "rss", u, 600, "cyber", False, n)

# ---- more US local newsrooms (Hearst /topstories-rss, Gray /arc/outboundfeeds, TEGNA /feeds/syndication), added Nov 30 2026 8:55 PM ET for the 2/min target
_more_local3 = """https://www.12news.com/feeds/syndication/rss/news|12News
https://www.abc10.com/feeds/syndication/rss/news|ABC10
https://www.azfamily.com/arc/outboundfeeds/rss/?outputType=xml|azfamily
https://www.firstcoastnews.com/feeds/syndication/rss/news|First Coast News
https://www.kalb.com/arc/outboundfeeds/rss/?outputType=xml|KALB
https://www.kcbd.com/arc/outboundfeeds/rss/?outputType=xml|KCBD
https://www.kens5.com/feeds/syndication/rss/news|KENS 5
https://www.ketv.com/topstories-rss|KETV
https://www.kgw.com/feeds/syndication/rss/news|KGW
https://www.kiiitv.com/feeds/syndication/rss/news|KIII
https://www.kold.com/arc/outboundfeeds/rss/?outputType=xml|KOLD
https://www.kplctv.com/arc/outboundfeeds/rss/?outputType=xml|KPLCTV
https://www.kptv.com/arc/outboundfeeds/rss/?outputType=xml|KPTV
https://www.krem.com/feeds/syndication/rss/news|KREM
https://www.ksdk.com/feeds/syndication/rss/news|KSDK
https://www.ksla.com/arc/outboundfeeds/rss/?outputType=xml|KSLA
https://www.ktvb.com/feeds/syndication/rss/news|KTVB
https://www.kvue.com/feeds/syndication/rss/news|KVUE
https://www.kwtx.com/arc/outboundfeeds/rss/?outputType=xml|KWTX
https://www.newscentermaine.com/feeds/syndication/rss/news|NEWS CENTER Maine
https://www.wafb.com/arc/outboundfeeds/rss/?outputType=xml|WAFB
https://www.wapt.com/topstories-rss|WAPT
https://www.wbir.com/feeds/syndication/rss/news|WBIR
https://www.wbrc.com/arc/outboundfeeds/rss/?outputType=xml|WBRC
https://www.wcnc.com/feeds/syndication/rss/news|WCNC
https://www.wcvb.com/topstories-rss|WCVB
https://www.wgal.com/topstories-rss|WGAL
https://www.wgrz.com/feeds/syndication/rss/news|WGRZ
https://www.whas11.com/feeds/syndication/rss/news|WHAS
https://www.wistv.com/arc/outboundfeeds/rss/?outputType=xml|WISTV
https://www.wjcl.com/topstories-rss|WJCL
https://www.wkyc.com/feeds/syndication/rss/news|WKYC
https://www.wlbt.com/arc/outboundfeeds/rss/?outputType=xml|WLBT
https://www.wlky.com/topstories-rss|WLKY
https://www.wltx.com/feeds/syndication/rss/news|WLTX
https://www.wmaz.com/feeds/syndication/rss/news|WMAZ
https://www.wmcactionnews5.com/arc/outboundfeeds/rss/?outputType=xml|Action News 5
https://www.wndu.com/arc/outboundfeeds/rss/?outputType=xml|WNDU
https://www.wnep.com/feeds/syndication/rss/news|WNEP
https://www.wpbf.com/topstories-rss|WPBF
https://www.wqad.com/feeds/syndication/rss/news|WQAD
https://www.wsfa.com/arc/outboundfeeds/rss/?outputType=xml|WSFA
https://www.wthr.com/feeds/syndication/rss/news|WTHR
https://www.wtoc.com/arc/outboundfeeds/rss/?outputType=xml|WTOC
https://www.wtsp.com/feeds/syndication/rss/news|WTSP
https://www.wtvg.com/arc/outboundfeeds/rss/?outputType=xml|WTVG
https://www.wvtm13.com/topstories-rss|WVTM
https://www.wxii12.com/topstories-rss|WXII
https://www.wyff4.com/topstories-rss|WYFF
https://www.wzzm13.com/feeds/syndication/rss/news|WZZM"""
for i, ln in enumerate(_more_local3.splitlines()):
    u, n = ln.split("|")
    _a("loc3_%02d" % i, "rss", u, 300, "", False, n, "na")
