"""Route table for add-on dashboard modules (hot-reloaded by server.py when this file or a module changes).
Each module exposes handle_get(path, qs) -> (code, body) and optionally handle_post(path, data) -> (code, body).
Add-ons are separate files: they never modify scanner.py, scoring, push.py or jets.py."""
ROUTES = {
    "/api/arcs": "arcs",
    "/api/arcs_window": "arcs",
    "/api/broadcasts": "broadcasts",
    "/api/broadcast_keywords": "broadcasts",
    "/api/resources": "resources",
    "/api/maps": "maps",
    "/api/timeline": "timeline",
    "/snapshots": "timeline",
    "/api/stream": "livepush",
    "/api/live_status": "livepush",
    "/api/streams": "streams",
    "/api/radio": "radio",
    "/api/geo": "visitor_geo",
    "/api/live_archive": "live_archive",
    "/api/tips": "tips",
    "/api/netstatus": "netstatus",
    "/api/netstatus/alerts": "netstatus",
    "/water": "water",              # Nov 27 2026 (Matt 11:24 PM): water treatment status tracker preview (/water, /api/water/data)
    "/api/water": "water",
    "/network": "netpages",         # t398: /network hub + /network/<slug> provider pages (aws, azure, m365, gcp, workspace, cloudflare, akamai)
    "/api/netmap": "netmap",        # Nov 23 2026 (pt1755u): /api/netmap/data|dc + net.js/net.css for the /network map page
    "/api/network": "netpages",     # t398: /api/network/<slug>/brief (accordion data) + /api/network/accordion.js
    "/api/vote": "votes",
    "/api/votes": "votes",
    "/api/user_ranked": "votes",
    "/api/solar_seismic": "solar_seismic",
    "/api/solar_quake": "solar_quake",   # Solar–Earthquake Correlation Lab (t242), precomputed by tools/solar_quake_build.py
    "/api/heatmap": "heatmap",
    "/api/rt": "realtime",           # Nov 21 2026 (pt1688u): live Wire + map stream: /api/rt/stream (SSE), /since, /status, /client.js
    "/og/card": "og_lite",          # Dec 5 2026 (Matt t615u, CD-109): per-story lightweight 1200x630 share card for /wire/<id>, ledger-checked; ahead of /og
    "/og/share": "share_card",       # Nov 25 2026: unique 1200x675 cards for the Post on X buttons (ahead of /og; falls back to share_cards.card_png)
    "/og/story": "story_image",     # Dec 4 2026 (t519u/t520u): the rank 7+ story's own x7 image (same bytes as the X post) as share card + page hero; ahead of /og
    "/og/topic": "topic_og",        # Dec 2 2026 (Matt t360u-t363u): 1200x630 approved topic catalog JPEGs for /wire story share cards (ahead of /og)
    "/share": "share_cards",         # Nov 25 2026: per-item Post on X landing pages (og:image + twitter:card) /share/<kind>/<id>
    "/api/share": "share_cards",     # bnshare.js + /api/share/tags (hashtags from x_share.py)
    "/nlwx": "nlwx",                 # Nov 27 2026: signed per-reader 24-hour weather strip PNG for the newsletter (/nlwx/<data>.<sig>.png)
    "/og": "og",                     # per-page Open Graph / Twitter share images (1200x630)
    "/map": "signal_map",             # Global signal map (Control panel v2 look): /map page. Not /maps (printable maps tab).
    "/santa": "signal_map",            # t518u: Santa Tracker aliases; always 302 to /map (noindex). Feature is off unless BN_SANTA=1.
    "/santa-tracker": "signal_map",
    "/santatracker": "signal_map",
    "/norad-santa": "signal_map",
    "/noradsanta": "signal_map",
    "/api/signal/feed-health": "feed_health",  # Nov 23 2026: Wire/home staleness; must sit above /api/signal
    "/api/signal": "signal_map",      # /api/signal/app.js, leaflet, world.geojson. Dots come from /api/state, not a new feed.
    "/api/weather": "weather",
    "/api/refresh-all": "refresh_all",   # Nov 13: top-bar "Refresh data" (one shared refresh per 60 s; BN_REFRESH_ALL=0 = off)
    "/api/trends": "trends",
    "/api/wire_history": "wire_history",   # Wire tab scrollable history + ARCHIVE items (t246)
    "/api/wire_page": "wire_page",         # /api/wire_page/app.js|app.css for the /wire listing (Nov 14 rethink)
    "/api/noise": "bnoise",
    "/api/politics": "politics",
    "/api/games": "games",
    "/api/translate/wire": "wire_translate",   # Dec 2 2026 (Matt t295u): Wire stories in the visitor's site language; must sit above /api/translate
    "/api/translate": "translate",
    "/guides": "static_files",
    "/maps": "static_files",
    "/img": "static_files",
    "/audio": "static_files",          # War Room DEFCON Pulse critical-alert tone (Matt t145u)
    "/favicon.ico": "static_files",
    "/favicon.svg": "static_files",          # root aliases of the BN tile icon set + BIMI mail logo (t382)
    "/safari-pinned-tab.svg": "static_files",
    "/browserconfig.xml": "static_files",
    "/bimi": "static_files",
    "/theme.css": "static_files",
    "/bn-progress.js": "static_files",       # shared search progress bar (t480)
    "/bn-progress.css": "static_files",
    "/bn-refresh.js": "static_files",        # shared #293 Refresh fill button
    "/bn-refresh.css": "static_files",
    "/bn-ga-events.js": "static_files",  # GA4 event module, loaded only with the GA tag (analyst, Nov 2)
    "/sitenav.js": "sitenav",       # shared tab bar + per-page/tab SEO (t301/t302)
    "/sitenav.css": "sitenav",
    "/linkguard.js": "bn_extras",   # hides links the nightly link checker flagged dead (t338)
    "/bn-icons.js": "bn_extras",    # emoji -> SVG icons (Nov 1)
    "/bn-apple.css": "apple_v1",     # apple_style_v1 phase 2 (Nov 3): minimal chrome + homepage; on by default; BN_APPLE=0 = off (-> 404)
    "/bn-apple.js": "apple_v1",
    "/bn-apple-home.js": "apple_v1",
    "/bn-lazy.js": "perf_load",
    "/bn-ga.js": "perf_load",
    "/cohesion.js": "perf_load",
    "/api/apple": "apple_v1",
    "/bn-v3.css": "design_v3",      # design v3 phase 1: tokens, full-page menu, accordions (Nov 2)
    "/bn-v3.js": "design_v3",
    "/api/v3": "design_v3",         # /api/v3/wire: Top of mind + What's coming bands (data/top_of_mind.json, data/whats_coming.json)
    "/bn-eggs.js": "bn_extras",     # discreet easter eggs (t347)
    "/api/linkcheck": "bn_extras",  # /api/linkcheck/dead: flagged URLs (tools/linkcheck.py nightly)
    "/fonts": "sitenav",            # self-hosted Montserrat + Inter woff2 (OFL), t323
    "/scoring": "scoring",
    "/about/scoring": "scoring",
    "/welcome": "welcome",          # first-visit onboarding (t1305u); static page
    "/welcome.js": "welcome",
    "/welcome.css": "welcome",
    "/privacy": "legal",            # Privacy Policy (t270), static page, served during warm-up
    "/privacy-policy": "legal",
    "/tos": "legal",                # Terms of Service (t270)
    "/terms": "legal",
    "/terms-of-service": "legal",
    "/cookies": "legal",            # seo/batch-1: Cookie Policy
    "/cookie-policy": "legal",
    "/privacy-choices": "legal",    # seo/batch-1: Your Privacy Choices (analytics opt-out)
    "/do-not-sell": "legal",
    "/setup": "setup_page",     # Nov 28 (Matt 7:39 AM ET): install app + alerts, per OS
    "/api/video_subs": "video_subs",
    "/vsubs": "video_subs",
    "/api/search": "search",
    "/newsletter": "newsletter",
    "/comms": "comms",            # pt2031u: Comms coming-soon lander (newsletter signup, source=comms); /comms/lab = hidden v1.0 test
    "/preview/story": "story_v4",  # Dec 3 2026 (Matt t463u): story page redesign PREVIEW only, noindex (story_v4.py); live /wire/<id> untouched. BN_STORY_V4_PREVIEW=0 = 404
    "/comms2": "comms2",          # Dec 3 2026 (Matt t153u): Comms 2.0 open Apple Messages sandbox (comms2.py); /comms untouched
    "/api/comms": "comms",        # Comms Lab v1.0: /api/comms/<asset>, /api/comms/firmware/*, /api/comms/relay/{send,poll}
    "/credits": "theme",            # Nov 17 (Matt 12:07): shared Image credits page fed from theme.CREDITS_LEDGER
    "/bnt": "theme",                # Nov 17 2026 new theme: /bnt/<css|js|json>, /bnt/media/<clip> (Range), /bnt/credits.txt (theme.py)
    "/api/intro": "intro_sx",      # Nov 28 2026: /api/intro/live (read-only strips for the "/" panels) + intro.css / intro.js (intro_sx.py)
    "/api/pulse": "pulse_v2",      # Nov 28 2026: /api/pulse/live (read-only roll-up for the "/" instrument) + pulse.css / pulse.js (pulse_v2.py)
    "/api/live": "theme",           # /api/live/summary: read-only numbers for "/" and the /live overview (theme.py)
    "/api/newsletter": "newsletter",
    "/sources": "sources",
    "/api/sources": "sources",
    "/wire-next": "wire_timeline",   # Nov 18: 301 to /wire (timeline is now the listing). Listed before /wire for clarity.
    "/wire-classic": "story",        # Nov 18: previous /wire listing, unlinked and noindex. Not under /wire/ so it needs its own prefix.
    "/api/wire_tl": "wire_timeline",  # its API: /api/wire_tl?before|after=<cursor>&q=&limit=, /api/wire_tl/meta|count|app.js|app.css
    "/wire2": "story",              # Push F: Wire v2 static assets (/wire2/static/*, wire_v2.handle_static)
    "/wire": "story",               # /wire = timeline (BN_WIRE_TIMELINE=0 restores the previous listing); /wire/<cluster_id> stays a story page
    "/social": "social",            # Videos & posts hub + /social/thumb/<file> hosted thumbnails (social.py, t303)
    "/api/social": "social",
    "/story": "social",             # /story/<slug>: one page per launch video (article + nocookie embed), hidden until publish_at (t311)
    "/api/spacex": "spacex",
    "/cern": "cern", "/lhc": "cern",   # CERN & LHC explainer (cern.py, Nov 13): /cern (+ /lhc, /cern/lhc aliases)
    "/api/cern": "cern",            # /api/cern/{status,opendata,live/<display>.png,img/<file>,app.js,app.css,ring.json}
    "/api/elon": "elon",            # old Elon Musk tab API (tab retired t353; #elon now redirects to #figures)
    "/people": "people",            # t1351u: /people index + /people/<slug> profiles (people.py; data in story_reports.json "people")
    "/api/people": "people",        # /api/people/img/<slug>.webp headshots, /api/people/people.js drawer motion
    "/api/media": "people",         # /api/media/<id>.<ext>: same-origin copies of the images listed in story_reports.json
    "/api/figures": "figures",      # Key Figures tab #figures (t353): neutral people-in-the-news cards
    "/api/finance": "finance",
    "/markets": "markets",           # Nov 18 (pt1661u): finance overview page + debt clock (markets.py, request-time cache, no threads)
    "/api/markets": "markets",       # /api/markets/data|app.js|app.css
    "/api/intel": "intel_streams",
    "/api/ai": "aithreats",          # tab #ai (t231; in the nav since t233)
    "/api/grid": "gridwatch",        # tab #grid (t231; in the nav since t233)
    "/api/gridstatus": "gridstatus", # #grid status map, local outages, weather-triggered checks (t234)
    "/grid": "netpages",             # Nov 24 2026 (Matt): The Grid (merged map + status board, netmap.py) and its subpages; /network 302s here. Old gridpage.py page kept, unrouted
    "/api/gridpage": "gridpage",     # /api/gridpage/data + grid.js / grid.css
    "/weather": "wxmap",             # Nov 22 2026 (pt1742u): full-screen Weather map page (menu link; replaces /live#weather)
    "/api/wxmap": "wxmap",           # /api/wxmap/frames|grid|alerts|storms|tropical + wx.js / wx.css
    "/mesh": "meshnet",             # Meshtastic (Nov 12): /mesh live public-node map + drop-off watch, /mesh/chat (own radio), /mesh/guide
    "/api/mesh": "meshnet",         # /api/mesh/{nodes,summary,signal,chat} + static JS/CSS (data/mesh_nodes.json from tools/meshtastic on the box)
    "/api/government": "government",   # Government tab #government (t247): index + org chart, government.db from government_collect.py
    "/api/gunlaws": "gunlaws",   # Gun Laws tab #gunlaws (t319): cases, bills, ballot measures, markets, estimates; gunlaws.db from gunlaws_collect.py
    "/api/midterms": "midterms",   # Midterms 2026 tab #midterms: races, ratings, polls vs markets, official live results (midterms.py)
    "/ready": "ready",              # seo/ready-hub: Everyday Readiness guides page (5 printable PDFs)
    "/static/og": "og_files",        # Dec 2 2026 (Matt t331u): rotating 1200x630 social share cards for the core pages (og_images.py), 1-day public cache
    "/static/ready": "ready_files",  # seo/ready-hub: the guide PDFs + first-page thumbnails (application/pdf, inline, 1-day cache)
    "/midterms": "midterms", "/election": "midterms", "/elections": "midterms",
    "/api/preppers": "preppers",
    "/games": "solo", "/preppers": "solo", "/bushcraft": "solo", "/medical": "solo", "/first-aid": "solo", "/noise": "solo", "/politics": "solo", "/government": "solo", "/figures": "solo", "/elon": "solo", "/ai": "solo", "/aithreats": "solo", "/ai-threats": "solo", "/gunlaws": "solo", "/spacex": "solo",   # Nov 24 2026 (pt1846u): reworked standalone pages (solo.py), unlisted until Matt approves
    "/api/solo": "solo",             # solo.css / solo.js and the emoji-free copy of each reworked tab add-on
    "/api/report": "reports",
    "/api/reports": "reports",
    "/report-status": "reports",
    "/crime": "crime",              # Crime tab (t392): /crime page + /api/crime/* (crime.db from crime_collect.py on the box)
    "/api/crime": "crime",
    "/stats": "stats",              # Public stats page (t385): aggregate site traffic + YouTube/X numbers (social_public_stats.json from the box)
    "/api/stats": "stats",
    "/manifest.webmanifest": "pwa",
    "/manifest.json": "pwa",
    "/site.webmanifest": "pwa",
    "/apple-touch-icon.png": "pwa",
    "/apple-touch-icon-precomposed.png": "pwa",
    "/icons": "pwa",
    "/install-guide.js": "pwa",
    "/install-guide.css": "pwa",
    "/bn-menu-city.js": "pwa",      # menu city animation (menu5.py)
    "/sw.js": "webpush",            # Alerts (t341): service worker at root scope, bell + panel, subscribe API (webpush.py)
    "/alerts.js": "webpush",
    "/alerts.css": "webpush",
    "/alerts": "webpush",
    "/api/alerts": "webpush",
    "/robots.txt": "growth",        # growth/SEO add-on (Nov 1): crawl rules, sitemap, cross-promo enhancer, story visuals
    "/sitemap.xml": "growth",
    "/llms.txt": "growth",           # seo/batch-1: site summary for AI tools
    "/news-sitemap.xml": "growth",   # seo/batch-1: Google News sitemap
    "/api/growth": "growth",
}
