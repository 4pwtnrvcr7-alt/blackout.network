"""Growth + SEO add-on (Nov 1, 2026): crawl files, cross-promotion assets and story-page visuals for BLACKOUT.NETWORK.
Routes (addons.py):
  /robots.txt                 crawl rules + Sitemap line (Cloudflare prepends its managed content-signals block)
  /sitemap.xml                home, standalone pages, public /story/<slug> pages and indexable /wire/<cluster_id> story pages
  /api/growth/app.js|app.css  site-wide enhancer loaded on every full page (server.pwa_head): Wire thumbnails (Short thumbnail
                              or a Natural Earth locator), people headshots, share buttons, in-feed follow cards, footer follow
                              block, post-signup follow prompt, ?q= search deep link
  /api/growth/world.webp      2:1 locator base map (Natural Earth, public domain), built by tools/growth_assets.py
  /api/growth/data            {shorts: {cluster_id: {yt, x, title}}, figures: [...]} for the enhancer
Data: social_shorts.json (box -> Render sync, written by /workspace/launch/growth/shorts_map.py), figures_photos.json.
Reads blackout.db read-only. Never touches scanner.py, scoring, push.py, jets.py or config.json. No cookies, no trackers."""
import os, re, json, time, sqlite3, html, base64
BASE = os.path.dirname(os.path.abspath(__file__))
ST = os.path.join(BASE, "growth_static")
SITE = "https://blackout.network"; BRAND = "BLACKOUT.NETWORK"
X_URL = "https://x.com/BlkoutNtw"; YT_URL = "https://www.youtube.com/@blkoutntw"; YT_SUB = YT_URL + "?sub_confirmation=1"
E = lambda s: html.escape(str(s if s is not None else ""), quote=True)
_C = {}

def _cached(key, ttl, fn):
    h = _C.get(key)
    if h and time.time() - h[0] < ttl: return h[1]
    v = fn(); _C[key] = (time.time(), v); return v

def _j(name, d):
    try:
        with open(os.path.join(BASE, name), encoding="utf-8") as f: return json.load(f)
    except Exception: return d

def utm(url, source, medium, campaign):
    return url + ("&" if "?" in url else "?") + f"utm_source={source}&utm_medium={medium}&utm_campaign={campaign}"

def shorts():
    d = _j("social_shorts.json", {})
    return d.get("shorts", {}) if isinstance(d, dict) else {}

def figures():
    def build():
        out = []
        for k, f in (_j("figures_photos.json", {}) or {}).items():
            if not f.get("img") or not f.get("name"): continue
            out.append({"key": k, "name": f["name"], "img": f"/api/figures/photo/{k}.webp", "author": f.get("author") or "",
                        "license": f.get("license") or "", "source": f.get("source") or ""})
        last = {}
        for f in out: last.setdefault(f["name"].split()[-1], []).append(f)
        for f in out:   # surname alone matches only when it is unique and long enough (e.g. "Zelenskyy", "Rubio")
            s = f["name"].split()[-1]; f["alias"] = s if len(last[s]) == 1 and len(s) >= 4 else ""
        return out
    return _cached("fig", 300, build)

def people_in(text, limit=3):
    t = text or ""; hits = []
    for f in figures():
        pats = [re.escape(f["name"])] + ([r"\b" + re.escape(f["alias"]) + r"(?:'s)?\b"] if f["alias"] else [])
        m = min((x.start() for p in pats for x in [re.search(p, t)] if x), default=None)
        if m is not None: hits.append((m, f))
    return [f for _, f in sorted(hits, key=lambda h: h[0])[:limit]]

def _ro():
    c = sqlite3.connect(f"file:{os.path.join(BASE, 'blackout.db')}?mode=ro", uri=True, timeout=10); c.row_factory = sqlite3.Row; return c

STATIC_PAGES = [("/", "hourly", "1.0"), ("/wire", "hourly", "0.9"), ("/newsletter", "daily", "0.9"), ("/comms", "weekly", "0.7"), ("/scoring", "weekly", "0.8"), ("/social", "hourly", "0.8"),
                ("/sources", "daily", "0.7"), ("/stats", "hourly", "0.6"), ("/crime", "hourly", "0.8"), ("/grid", "hourly", "0.8"), ("/mesh", "hourly", "0.7"), ("/mesh/chat", "weekly", "0.5"), ("/mesh/guide", "monthly", "0.6"), ("/cern", "weekly", "0.7"),
                ("/grid/aws", "hourly", "0.7"), ("/grid/azure", "hourly", "0.7"), ("/grid/m365", "hourly", "0.7"), ("/grid/gcp", "hourly", "0.7"),
                ("/grid/workspace", "hourly", "0.7"), ("/grid/cloudflare", "hourly", "0.7"), ("/grid/akamai", "hourly", "0.7"), ("/grid/starlink", "hourly", "0.7"), ("/grid/near", "weekly", "0.6"), ("/newsletter/sample", "daily", "0.5"),
                ("/cookies", "yearly", "0.2"), ("/privacy-choices", "yearly", "0.2"),
                ("/privacy", "yearly", "0.2"), ("/tos", "yearly", "0.2"),
                ("/midterms", "hourly", "0.8"), ("/ready", "monthly", "0.7"), ("/map", "hourly", "0.8"), ("/weather", "hourly", "0.8"), ("/markets", "hourly", "0.8"), ("/credits", "yearly", "0.3"), ("/setup", "monthly", "0.6")]   # /weather and /markets are live menu pages; /credits is in every footer   # seo/ready-hub: Everyday Readiness guides   # /map: global signal map
# seo/batch-1: /guides/*.html (HTML fragments, no <head>) removed until they are real pages

def sitemap():
    def build():
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        pages = STATIC_PAGES   # seo/batch-1: /stats was listed twice
        if os.environ.get("BN_MESH_UI", "0") != "1": pages = [x for x in pages if not x[0].startswith("/mesh")]   # Nov 17 (Matt 8:19 AM): /mesh unlisted
        pages = [x for x in pages if x[0] not in ("/social", "/stats", "/grid/near")]   # Nov 21 (Matt pt1687u): unlisted hubs stay reachable by URL
        try:
            import deactivated   # Nov 24 2026 (Matt): deactivated pages leave the sitemap
            pages = [x for x in pages if not deactivated.is_off(x[0])]
        except Exception: pass
        # t518u: Santa Tracker aliases must never appear in the sitemap (the feature is off unless BN_SANTA=1, and lives on /map).
        def _santa_loc(p):
            s = (p or "").split("?", 1)[0].rstrip("/").lower()
            return s in ("/santa", "/santa-tracker", "/santatracker", "/norad-santa", "/noradsanta") or s.startswith("/santa/")
        pages = [x for x in pages if not _santa_loc(x[0])]
        u = [(SITE + p, now if f in ("hourly", "daily") else None, f, pr) for p, f, pr in pages]
        try:
            import social
            for s in social.stories(public_only=True):
                if s.get("slug"): u.append((f"{SITE}/story/{s['slug']}", s.get("publish_at"), "weekly", "0.7"))
        except Exception: pass
        try:
            c = _ro()
            try:   # same rule as story.py: watchlist stories and rank < 3 are noindex, so they stay out of the sitemap
                rows = c.execute("SELECT cluster_id, updated FROM clusters WHERE watchlist=0 AND COALESCE(rank,0)>=3 AND updated>=? "
                                 "ORDER BY rank DESC, updated DESC LIMIT 2000", (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 30 * 86400)),)).fetchall()
            finally: c.close()
            for r in rows: u.append((f"{SITE}/wire/{r['cluster_id']}", r["updated"], "hourly", "0.6"))
        except Exception: pass
        u = [row for row in u if not _santa_loc(row[0][len(SITE):] if row[0].startswith(SITE) else row[0])]
        x = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        for loc, lm, f, pr in u:
            x.append(f"<url><loc>{E(loc)}</loc>" + (f"<lastmod>{E(lm)}</lastmod>" if lm else "") + f"<changefreq>{f}</changefreq><priority>{pr}</priority></url>")
        x.append("</urlset>")
        return "\n".join(x).encode()
    v = _cached("sm", 600, build)
    if b"/wire/" not in v and _C.get("sm") and _C["sm"][0] > time.time() - 30: _C["sm"] = (time.time() - 570, v)   # data not synced yet: retry in ~30 s
    return v

def news_sitemap():
    """seo/batch-1: Google News sitemap: indexable /wire stories (same rule as sitemap) and public /story pages from the last 48 h."""
    def build():
        cut = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 48 * 3600)); u = []
        try:
            import social
            for s in social.stories(public_only=True):
                if s.get("slug") and (s.get("publish_at") or "") >= cut: u.append((f"{SITE}/story/{s['slug']}", s["publish_at"], s.get("title") or ""))
        except Exception: pass
        try:
            c = _ro()
            try: rows = c.execute("SELECT cluster_id, first_seen, title FROM clusters WHERE watchlist=0 AND COALESCE(rank,0)>=3 AND first_seen>=? "
                                  "ORDER BY first_seen DESC LIMIT 1000", (cut,)).fetchall()
            finally: c.close()
            try: import site_page as S; ct = S.clean_title
            except Exception: ct = lambda t: t or ""
            for r in rows: u.append((f"{SITE}/wire/{r['cluster_id']}", r["first_seen"], ct(r["title"])))
        except Exception: pass
        x = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">']
        for loc, pub, title in u[:1000]:
            x.append(f"<url><loc>{E(loc)}</loc><news:news><news:publication><news:name>{BRAND}</news:name><news:language>en</news:language></news:publication>"
                     f"<news:publication_date>{E(pub)}</news:publication_date><news:title>{E(title[:200])}</news:title></news:news></url>")
        x.append("</urlset>")
        return "\n".join(x).encode()
    return _cached("nsm", 300, build)

# Matt t251u: search engines and social-card bots are welcome. AI training / bulk scrapers
# are disallowed. A crawler that matches a named group ignores the "*" group, so allowed
# groups repeat the private-path disallows (including /api/).
_PRIVATE = ["/test", "/ops/", "/internal/", "/api/", "/api/reports/", "/newsletter/confirm", "/newsletter/manage", "/newsletter/unsubscribe", "/report-status", "/alerts/"]
_ALLOW_BOTS = ["*", "Googlebot", "Bingbot", "DuckDuckBot", "Applebot", "Twitterbot", "facebookexternalhit", "LinkedInBot", "Discordbot", "Slackbot"]
_DENY_BOTS = ["GPTBot", "CCBot", "Bytespider", "ClaudeBot", "Amazonbot", "AhrefsBot", "SemrushBot", "MJ12bot", "DotBot", "PetalBot",
              "BLEXBot", "DataForSeoBot", "OAI-SearchBot", "ChatGPT-User", "PerplexityBot", "Google-Extended", "Applebot-Extended"]
ROBOTS = ("# BLACKOUT.NETWORK crawl rules.\n"
          "# Search engines and social preview bots are welcome. AI training and bulk scrapers are not.\n"
          "# Site summary: " + SITE + "/llms.txt\n\n"
          + "\n".join("User-agent: " + b + "\nAllow: /\n" + "".join("Disallow: " + d + "\n" for d in _PRIVATE) for b in _ALLOW_BOTS)
          + "\n"
          + "\n".join("User-agent: " + b + "\nDisallow: /\n" for b in _DENY_BOTS)
          + f"\nSitemap: {SITE}/sitemap.xml\nSitemap: {SITE}/news-sitemap.xml\n")

# seo/batch-1: /llms.txt (llmstxt.org format): a short, factual summary of the site for AI tools, in the organization's voice.
LLMS = f"""# {BRAND}

> {BRAND} is a free early-warning threat monitor. We track outbreaks, earthquakes, space weather, severe weather, cyber attacks,
> infrastructure outages and conflict, rank every story 0-10 with published rules, and link every report to its original source.

Ranks are produced by published scoring rules and are confirmed by counting independent sources. The data is for research
and situational awareness only; it is not an official warning service. Follow official agencies for instructions in an emergency.

## Key sections

- [The Wire]({SITE}/wire): the live, ranked threat feed
- [Story pages]({SITE}/sitemap.xml): one page per ranked story at /wire/<id>, with a timeline and every source linked
- [Heat Map]({SITE}/map): live global signal map
- [Newsletter]({SITE}/newsletter): the free 7 AM / 7 PM ET email brief, double opt-in
- [Comms]({SITE}/comms): Comms — coming soon.
- [Install the app]({SITE}/setup): install BLACKOUT.NETWORK and turn on alerts
- [Off-grid network map]({SITE}/mesh): live map of public off-grid mesh radios and an off-grid setup guide ({SITE}/mesh/guide)
## Live pages

- [The Grid]({SITE}/grid): live status of the U.S. power grid operators, outages by state, internet, mobile, cloud and apps
- [Weather]({SITE}/weather): current conditions, severe-weather alerts and the forecast
- [Markets]({SITE}/markets): global markets and the U.S. national debt clock
- [Everyday Readiness]({SITE}/ready): printable one-page preparedness guides

## Policies

- [Privacy Policy]({SITE}/privacy)
- [Cookie Policy]({SITE}/cookies)
- [Your Privacy Choices]({SITE}/privacy-choices)
- [Terms of Service]({SITE}/tos)

## Contact and channels

- Email: hello@blackout.network
- X: {X_URL}
- YouTube: {YT_URL}
"""

# ---------- server-rendered extras for /wire/<cluster_id> story pages (story.py) ----------
def locator_html(lat, lon, label=""):
    try: lat, lon = float(lat), float(lon)
    except Exception: return ""
    x = (lon + 180) / 360; y = (90 - lat) / 180
    return (f'<figure class="bng-loc bng-loc-lg" style="--fx:{x:.4f};--fy:{y:.4f}" role="img" aria-label="Locator map: {E(label or "event location")}">'
            f'<img class="bng-map" src="/api/growth/world.webp" alt="" width="1600" height="800" decoding="async">'
            f'<span class="bng-dot"></span><figcaption>{E(label)}<small>Map: Natural Earth (public domain)</small></figcaption></figure>')

def share_html(url, text, campaign="story", intent=None):
    from urllib.parse import quote
    u = utm(url, "x", "social", campaign)
    if not intent:
        intent = f"https://x.com/intent/post?text={quote(text[:200])}&url={quote(u)}&via=BlkoutNtw"
    return (f'<div class="bng-share" data-url="{E(url)}" data-text="{E(text[:200])}"><span class="bng-share-l">Share</span>'
            f'<a class="bng-sb" href="{E(intent)}" target="_blank" rel="noopener noreferrer">Post on X</a>'
            f'<button type="button" class="bng-sb bng-copy">Copy link</button><button type="button" class="bng-sb bng-native" hidden>Share…</button>'
            f'<button type="button" class="bng-sb bng-mesh" hidden aria-haspopup="dialog" title="Send this story to a mesh channel from your own radio">Push to Mesh</button></div>')

def people_html(text):
    ps = people_in(text)
    if not ps: return ""
    return ('<div class="bng-people" aria-label="People in this story">' + "".join(
        f'<a class="bng-person" href="/#figures" title="{E(p["name"])} · Photo: {E(p["author"])}, {E(p["license"])}">'
        f'<img src="{E(p["img"])}" alt="{E(p["name"])}" width="32" height="32" loading="lazy" decoding="async" onerror="this.style.visibility=\'hidden\'"><span>{E(p["name"])}</span></a>' for p in ps) + '</div>')

def short_html(cid, title):
    s = shorts().get(cid)
    if not s or not re.match(r"^[\w-]{11}$", s.get("yt") or ""): return "", None
    y = s["yt"]
    h = (f'<section class="card"><h2>Watch the 60-second Short</h2><div class="vid bng-short"><img src="https://i.ytimg.com/vi/{y}/hqdefault.jpg" alt="{E(title)}: BLACKOUT.NETWORK Short" width="480" height="360" fetchpriority="high">'
         f'<button type="button" data-yt="{y}" aria-label="Play: {E(title)}"><span class="play"></span></button><span class="note">YouTube · @blkoutntw</span></div>'
         f'<div class="btns"><a class="btn p" href="https://www.youtube.com/shorts/{y}" target="_blank" rel="noopener">Watch on YouTube</a>'
         + (f'<a class="btn" href="{E(s["x"])}" target="_blank" rel="noopener">See it on X</a>' if (s.get("x") or "").startswith("https://x.com/") else "")
         + f'<a class="btn" href="{YT_SUB}" target="_blank" rel="noopener">Subscribe</a></div></section>')
    return h, f"https://i.ytimg.com/vi/{y}/hqdefault.jpg"

def follow_html():
    """Site-wide follow band (Matt 5:28 PM): no card box, outlined monochrome buttons, email first."""
    ix = '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path fill="currentColor" d="M18.9 2H22l-7.6 8.7L23 22h-6.8l-5.3-6.9L4.8 22H1.7l8.1-9.3L1 2h7l4.8 6.3L18.9 2zm-1.2 18h1.7L7.1 3.9H5.3L17.7 20z"/></svg>'
    iy = '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="M23 7.2a3 3 0 0 0-2.1-2.1C19 4.6 12 4.6 12 4.6s-7 0-8.9.5A3 3 0 0 0 1 7.2 31 31 0 0 0 .5 12a31 31 0 0 0 .5 4.8 3 3 0 0 0 2.1 2.1c1.9.5 8.9.5 8.9.5s7 0 8.9-.5a3 3 0 0 0 2.1-2.1 31 31 0 0 0 .5-4.8 31 31 0 0 0-.5-4.8zM9.7 15.1V8.9l5.8 3.1-5.8 3.1z"/></svg>'
    im = '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path fill="currentColor" d="M3 5h18a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1zm1 2.3V17h16V7.3l-8 5.3-8-5.3zM5.6 7l6.4 4.2L18.4 7H5.6z"/></svg>'
    return ('<section class="bng-foot" id="bng_follow" aria-labelledby="bng_follow_h"><p class="bng-follow-k" id="bng_follow_h">Follow</p>'
            '<p class="bng-follow-l">Ranked, sourced alerts as they happen.</p><div class="bng-btns">'
            f'<a class="bng-btn" href="/newsletter">{im}<span>Get the free brief</span></a>'
            f'<a class="bng-btn" href="{X_URL}" target="_blank" rel="noopener">{ix}<span>Follow @BlkoutNtw</span></a>'
            f'<a class="bng-btn" href="{YT_SUB}" target="_blank" rel="noopener">{iy}<span>Subscribe on YouTube</span></a></div></section>')

def org_ld():
    return {"@type": ["Organization", "NewsMediaOrganization"], "@id": SITE + "/#org", "name": BRAND, "alternateName": ["BLACKOUT NETWORK", "blackout.network"], "url": SITE + "/",
            "logo": {"@type": "ImageObject", "url": SITE + "/icons/icon-512.png", "width": 512, "height": 512},
            "image": SITE + "/static/og/home-02.jpg?v=20261202", "slogan": "Global threat monitoring", "email": "hello@blackout.network", "publishingPrinciples": SITE + "/scoring",
            "sameAs": [X_URL, YT_URL], "address": {"@type": "PostalAddress", "postOfficeBoxNumber": "1228", "addressLocality": "Lake Mary",
            "addressRegion": "FL", "postalCode": "32746", "addressCountry": "US"}}

def home_ld():
    return {"@context": "https://schema.org", "@graph": [org_ld(), {"@type": "WebSite", "@id": SITE + "/#website", "url": SITE + "/", "name": BRAND,
            "description": "Independent, sourced early-warning signals on US and global threats: threat alerts and breaking news, updated around the clock. Not official alerts.",
            "publisher": {"@id": SITE + "/#org"}, "inLanguage": "en",
            "potentialAction": {"@type": "SearchAction", "target": {"@type": "EntryPoint", "urlTemplate": SITE + "/?q={search_term_string}"},
                                "query-input": "required name=search_term_string"}}]}

def home_ld_tag():
    return ('<script type="application/ld+json">' + json.dumps(home_ld(), ensure_ascii=False).replace("</", "<\\/") + "</script>").encode()

_FILE_CACHE = {}
def _file(name, ctype):
    # Prefer name.b64 when present (GitHub push_files cannot take binaries; same pattern as og_files.py).
    if name in _FILE_CACHE:
        return 200, _FILE_CACHE[name], ctype
    st = os.path.join(ST, name)
    b64 = st + ".b64"
    if os.path.isfile(b64):
        with open(b64, "rb") as f: body = base64.b64decode(f.read())
    else:
        with open(st, "rb") as f: body = f.read()
    _FILE_CACHE[name] = body
    return 200, body, ctype

def handle_get(path, qs):
    if path == "/robots.txt": return 200, ROBOTS.encode(), "text/plain; charset=utf-8"
    if path == "/llms.txt":   # Nov 17 (Matt 8:19 AM): /mesh lines unlisted unless BN_MESH_UI=1
        txt = LLMS if os.environ.get("BN_MESH_UI", "0") == "1" else "\n".join(l for l in LLMS.split("\n") if "/mesh" not in l)
        try:
            import deactivated, re as _re   # Nov 24 2026: no deactivated pages in llms.txt
            txt = "\n".join(l for l in txt.split("\n") if not any(deactivated.href_off(u) for u in _re.findall(r"https?://(?:www\.)?blackout\.network(/[^\s)\]>\"']*)", l)))
        except Exception: pass
        return 200, txt.encode(), "text/plain; charset=utf-8"
    if path == "/sitemap.xml": return 200, sitemap(), "application/xml; charset=utf-8"
    if path == "/news-sitemap.xml": return 200, news_sitemap(), "application/xml; charset=utf-8"
    if path == "/api/growth/app.js": return _file("app.js", "application/javascript; charset=utf-8")
    if path == "/api/growth/app.css": return _file("app.css", "text/css; charset=utf-8")
    if path == "/api/growth/world.webp": return _file("world.webp", "image/webp")
    if path == "/api/growth/data":
        return 200, {"shorts": shorts(), "figures": [{k: f[k] for k in ("name", "alias", "img", "author", "license")} for f in figures()],
                     "links": {"x": X_URL, "youtube": YT_URL, "youtube_sub": YT_SUB, "newsletter": SITE + "/newsletter"}}
    return 404, {"error": "not found"}
