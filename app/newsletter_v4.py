"""BLACKOUT.NETWORK brief, layout v4 (Matt, Nov 17 2026 4:11 PM ET): the site's SpaceX-style design in email.

On by default. Kill switch: Render env BN_NL_V4=0 (or "template": "v2"/"v1" in newsletter_config.json) -> layout v2.
newsletter.render() calls render() here first and falls back to v2 (then v1) if anything in this module raises.
Issue selection, the brief gate, the QA gate (same data-bn-h headline markers), tracking and every footer control are unchanged.

Design: near-black, white/grey type, generous spacing, minimal text. Plain-text "blackout.network" wordmark,
"Global threat monitoring" tagline. One large full-width lead image, then each story: picture, rank line (option A: greys
brightening to white, red only for 7+), short headline, one-sentence summary, outlined white "Read the full story" button.
No credits under images (footer "Image credits" link to /credits), no yellow/green/amber, no PayPal/donate.
Email-safe: one 600px table column, inline styles, hosted JPEG/PNG only, dark locked for iOS Mail / Apple Mail.
"""
import html, os
import newsletter_v2 as V2

E = lambda s: html.escape("" if s is None else str(s), quote=True)
FACE = V2.FACE
BG, SURF, LINE = "#000000", "#0E0F11", "#26282C"
TX, BODY, MU, DIM = "#FFFFFF", "#C7C7CC", "#8E8E93", "#6E6E73"
RED = "#FF4D4F"
WORDMARK, TAGLINE = "blackout.network", "Global threat monitoring"
RANK_GREY = {0: "#636366", 1: "#636366", 2: "#6E6E73", 3: "#7C7C80", 4: "#8E8E93", 5: "#AEAEB2", 6: "#E5E5EA"}
W = 600

def on(c=None):
    if os.environ.get("BN_NL_V4", "").strip() == "0": return False
    return str((c or {}).get("template") or "").lower() not in ("v1", "v2")

def _N(): return V2._N()

def HERO_STILL(c):
    """The site's own full-screen hero still (Earth from orbit, listed on /credits). Used when the lead story has no real photo."""
    return {"src": f"{V2._base(c)}/bnt/media/planet-d.jpg", "alt": "Earth from orbit", "kind": "hero", "credit": None}

# ------------------------------------------------------------------ topic divider images (Matt 4:21 PM: fresh every issue)
TOPIC_LABEL = {"war": "War & Conflict", "health": "Outbreaks & Health", "hazards": "Weather & Disasters", "cyber": "Cyber & Infrastructure",
               "politics": "Politics", "space": "Space", "money": "Money & Markets", "world": "World"}
_POOL = None
def pool():
    global _POOL
    if _POOL is None:
        try:
            import json
            d = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "newsletter_pool.json")))
            _POOL = {}
            for im in d.get("images") or []: _POOL.setdefault(im["topic"], []).append(im)
        except Exception:
            _POOL = {}
    return _POOL

def issue_no(issue):
    """Monotonic issue number: two per day (morning/evening; breaking/special share the evening slot's neighbour)."""
    N = _N(); d = issue["end"].astimezone(N.ET).date()
    return d.toordinal() * 2 + (0 if issue.get("slot") == "morning" else 1)

LOG = "/workspace/launch/newsletter/nl_image_log.json"   # box-only used-image log (absent on Render: skipped)
_KIND_RX = (("quake", r"earthquake|quake|seismic|aftershock|tsunami|magnitude|\bM\s?\d\.\d\b"),
            ("fire", r"wildfire|bushfire|forest fire|\bfires?\b|blaze"),
            ("storm", r"hurricane|typhoon|cyclone|tornado|tropical storm|storm|blizzard|monsoon"))
def hazard_kind(text):
    """Dec 2: which hazard photo family fits a lead story: quake | fire | storm | None (flood, volcano, mixed: no matching photo)."""
    import re as _re
    t = str(text or "")
    for kind, rx in _KIND_RX:
        if _re.search(rx, t, _re.I): return kind
    return None

def lead_text(it):
    return " ".join(str(it.get(k) or "") for k in ("display_title", "title", "what")) if it else ""

def pick(topic, issue, c, lead=None):
    """Divider image for one topic in this issue. Unique forever (Matt pt647u, Dec 5 2026: one lab photo ran about 10 times): nl_images.choose takes
    the lead story's own /og/card/<id>.jpg, else a catalog photo the image ledger does not hold, else nothing. For the hazards topic a catalog
    photo must match the lead story's hazard (quake photo for a quake, never a hurricane); with none the Earth-from-orbit still is the only
    catalog candidate, and once used it is gone for good. -> {"src","alt"} or None (no image)."""
    import nl_images as NI
    P = pool().get(topic) or pool().get("world") or []
    hero = False
    if topic == "hazards":
        kind = hazard_kind(lead_text(lead)) if lead is not None else None
        P = [im for im in P if im.get("kind") == kind] if kind else []
        if not P: P = [{"name": "planet-d.jpg"}]; hero = True
    if not P: return None
    base = V2._base(c)
    try: im = NI.choose(issue, f"divider:{topic}", base, P, cid=(lead or {}).get("cluster_id"), title=(lead or {}).get("title"), start=issue_no(issue) % len(P))
    except Exception: im = None   # the picture helper must never break a send: no image
    if not im: return None
    try:
        if os.path.isdir(os.path.dirname(LOG)) and im.get("name"):
            import json
            lg = json.load(open(LOG)) if os.path.exists(LOG) else {}
            lg.setdefault(str(issue_no(issue)), {})[topic] = im["name"]
            json.dump(lg, open(LOG, "w"), indent=1)
    except Exception:
        pass
    return {"src": im["src"], "alt": "Earth from orbit" if hero and im.get("name") else "", "kind": "divider", "credit": None}

def _divider(topic, issue, c, first=False, url=None, lead=None):
    im = pick(topic, issue, c, lead=lead)
    lab = (f'<div class="bnm" style="font:600 12px/18px {FACE};letter-spacing:2.4px;color:{MU}">{E(TOPIC_LABEL.get(topic, "World").upper())}</div>')
    out = _row(lab, ("8px" if first else "64px") + " 24px 16px 24px")
    if im:
        img = (f'<img src="{E(im["src"])}" width="{W}" alt="" style="display:block;width:100%;max-width:{W}px;'
               f'height:auto;border:0;outline:none;background:{SURF}">')
        if url:
            img = f'<a href="{E(url)}" style="display:block;text-decoration:none;border:0">{img}</a>'
        out += f'<tr><td style="padding:0;background:{BG}">{img}</td></tr>'
    return out

def rank_col(rk):
    rk = max(0, min(10, int(rk or 0)))
    return RED if rk >= 7 else RANK_GREY.get(rk, "#E5E5EA")

def _rank_line(it, extra=()):
    N = _N(); parts = []
    if it.get("rank") is not None:
        rk = max(0, min(10, int(it.get("rank") or 0))); name = it.get("tier") or N.tier(rk)[0]
        parts.append(f'<span style="color:{rank_col(rk)};font-weight:700">RANK {rk}' + (f' &middot; {E(str(name).upper())}' if name else "") + '</span>')
    place = (it.get("where") or "").strip()
    try:
        import nl_place as _NP; place = _NP.fix_place(place, it.get("lat"), it.get("lon"), f'{it.get("title")} {it.get("what") or ""}') if place else place
    except Exception: pass
    if place and V2._place_named(place, it): parts.append(f'<span style="color:{MU}">{E(N._one_line(place, 34).upper())}</span>')
    if it.get("update"): parts.append(f'<span style="color:{TX}">UPDATE</span>')
    if it.get("editorial") or it.get("section") == "watchlist": parts.append(f'<span style="color:{MU}">UNCONFIRMED</span>')
    parts += list(extra)
    if not parts: return ""
    sep = f'<span style="color:{DIM}"> &nbsp;&middot;&nbsp; </span>'
    return f'<div style="font:600 12px/18px {FACE};letter-spacing:1.6px;margin:0 0 10px 0">{sep.join(parts)}</div>'

def _headline(text, big=False, url=None):
    sz = "30px/36px" if big else "22px/28px"
    inner = E(text)
    if url:
        inner = (f'<a href="{E(url)}" class="bnt" style="color:{TX};text-decoration:none">{inner}</a>')
    return (f'<div class="bnt bnh1" data-bn-h="1" style="font:600 {sz} {FACE};letter-spacing:-0.3px;color:{TX};text-align:left;margin:0">'
            f'{inner}</div>')

def _summary(text):
    return f'<p class="bnx" style="margin:12px 0 0 0;font:400 16px/25px {FACE};color:{BODY};text-align:left">{E(text)}</p>'

def button(label, url):
    """Bulletproof outlined white button (monochrome, no fill)."""
    return ('<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:22px 0 0 0"><tr>'
            f'<td style="border:1px solid {TX};border-radius:999px;mso-padding-alt:12px 26px">'
            f'<a href="{E(url)}" class="bnt" style="display:inline-block;padding:13px 26px;font:600 14px/18px {FACE};letter-spacing:1.4px;'
            f'color:{TX};text-decoration:none;text-transform:uppercase;border-radius:999px">{E(label)}</a></td></tr></table>')

def _img(im, refs, full=False):
    cr = im.get("credit")
    if cr: refs.credit(cr["subject"], cr["kind"], cr["who"], cr["link"], cr["year"])   # credits list lives on /credits + text part
    w = W if full else W - 48
    return (f'<img src="{E(im["src"])}" width="{w}" alt="{E(im["alt"])}" style="display:block;width:100%;max-width:{w}px;height:auto;'
            f'border:0;outline:none;background:{SURF};color:{MU};font:400 14px/20px {FACE}">')

def _row(inner, pad="0 24px", bg=BG):
    return f'<tr><td class="bnpad" bgcolor="{bg}" style="padding:{pad};background:{bg};text-align:left">{inner}</td></tr>'

def _rule():
    return _row(f'<div style="height:1px;line-height:1px;font-size:0;background:{LINE}">&nbsp;</div>', "0 24px")

def _section(label):
    return _row(f'<div class="bnm" style="font:600 12px/18px {FACE};letter-spacing:2.4px;color:{MU}">{E(label.upper())}</div>', "48px 24px 0 24px")

def story(it, c, refs, lead=False, label="Read the full story", url=None, head=None, text=None, first=False, big=False):
    N = _N()
    url = url or (N.wire_url(it["cluster_id"], c=c) if it.get("cluster_id") else None)
    if not url: return ""   # never show a story with no page to open
    head = head or N.card_headline(it)
    s = text if text is not None else V2.summary(it)
    body = _rank_line(it) + _headline(head, big=big, url=url) + (_summary(s) if s else "")
    al = N.also_line(it)
    if al: body += _summary(al)
    body += button(label, url)
    if first: return _row(body, "30px 24px 0 24px")
    return _row(f'<div style="height:1px;line-height:1px;font-size:0;background:{LINE}">&nbsp;</div>', "36px 24px 0 24px") + _row(body, "30px 24px 0 24px")

def _masthead(issue, c):
    N = _N(); lab = N.slot_label(issue["slot"]); day = issue.get("label") or issue["end"].astimezone(N.ET).strftime("%A, %B %-d")
    return _row(f'<a href="{E(V2._base(c))}/" class="bnt" style="font:600 22px/26px {FACE};letter-spacing:-0.2px;color:{TX};text-decoration:none">{WORDMARK}</a>'
                f'<div class="bnm" style="font:400 13px/18px {FACE};letter-spacing:1.8px;color:{MU};margin:6px 0 0 0">{TAGLINE.upper()}</div>'
                f'<div class="bnm" style="font:400 13px/18px {FACE};letter-spacing:1.8px;color:{DIM};margin:22px 0 0 0">{E(lab.upper())} BRIEF &middot; {E(day.upper())}</div>',
                "36px 24px 28px 24px")

def _top_list(pool, c, first=False):
    """Numbered Right Now list: each row is a tappable link to that story's page. Items with no story URL are dropped."""
    N = _N(); rows = []
    for it in pool or []:
        url = N.wire_url(it["cluster_id"], c=c) if it.get("cluster_id") else None
        if not url: continue
        rows.append((it, url))
    if len(rows) < 2: return ""
    li = "".join(
        f'<tr><td valign="top" style="padding:0;border-top:1px solid {LINE}">'
        f'<a href="{E(url)}" class="bnt" style="display:block;padding:14px 0;font:700 16px/23px {FACE};color:{TX};'
        f'text-align:left;text-decoration:none">{i}. {E(N.card_headline(it))}</a></td></tr>'
        for i, (it, url) in enumerate(rows, 1))
    return (_row(f'<div class="bnm" style="font:600 12px/18px {FACE};letter-spacing:2.4px;color:{MU}">RIGHT NOW</div>', "0 24px")
            + _row(f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:14px 0 0 0">{li}</table>', "0 24px"))

def _line(title, url, meta):
    return _row(f'<a href="{E(url)}" class="bnt" style="display:block;padding:14px 0;border-top:1px solid {LINE};text-decoration:none">'
                f'<span style="display:block;font:500 16px/23px {FACE};color:{TX}">{E(title)}</span>'
                f'<span class="bnm" style="display:block;font:400 13px/19px {FACE};color:{MU};margin-top:4px">{meta}</span></a>', "0 24px")

def _footer(links, c, why):
    N = _N(); addr, addr_html = N._addr(c); L = V2._top_links(links); base = V2._base(c)
    F = f"font:400 12px/19px {FACE};color:{DIM}"
    lk = lambda lab, url: (f'<a href="{E(url)}" class="bnm" style="display:inline-block;padding:10px 18px 10px 0;font:500 13px/20px {FACE};'
                           f'color:{MU};text-decoration:underline">{lab}</a>')
    ctl = [("Live site", base + "/"), ("How we score", L["scoring"]), ("Image credits", base + "/credits"), ("Forward to a friend", N.FORWARD_URL)]
    ctl2 = [("Manage subscription", L.get("categories") or L.get("manage")), ("Sources", L.get("sources") or L.get("site"))]
    if L.get("stop_tracking"): ctl2.append(("Stop tracking my opens and clicks", L["stop_tracking"]))
    ctl2.append(("Unsubscribe (one click)", L["unsubscribe"]))
    if L.get("breaking_off"): ctl2.append(("Stop breaking alerts", L["breaking_off"]))
    return ('<!--bn-footer-->' + _row(f'<div style="height:1px;line-height:1px;font-size:0;background:{LINE}">&nbsp;</div>', "64px 24px 0 24px")
            + _row(f'<div class="bnt" style="font:600 18px/22px {FACE};color:{TX}">{WORDMARK}</div>'
                   f'<div class="bnm" style="font:400 12px/18px {FACE};letter-spacing:1.6px;color:{MU};margin:4px 0 18px 0">{TAGLINE.upper()}</div>'
                   + "".join(lk(a, b) for a, b in ctl) + '<br>' + "".join(lk(a, b) for a, b in ctl2 if b), "26px 24px 0 24px")
            + _row(f'<p class="bnm" style="margin:0 0 8px 0;{F}">{E(why)}</p>'
                   f'<p class="bnm" style="margin:0;{F}">{N.BRAND} &middot; {addr_html}</p>', "18px 24px 40px 24px"))

CSS = (":root{color-scheme:dark only;supported-color-schemes:dark}"
       f"body,.bnb{{background:{BG}!important;color:{TX}!important}}.bnt{{color:{TX}!important}}.bnm{{color:{MU}!important}}.bnx{{color:{BODY}!important}}"
       "@media (prefers-color-scheme: light){"
       f"body,.bnb{{background:{BG}!important;color:{TX}!important}}.bnt{{color:{TX}!important}}.bnm{{color:{MU}!important}}.bnx{{color:{BODY}!important}}}}"
       f"[data-ogsc] .bnt{{color:{TX}!important}}[data-ogsb] .bnb{{background:{BG}!important}}"
       "a[x-apple-data-detectors]{color:inherit!important;text-decoration:none!important}"
       "u + .body .bnb{background:#000!important}"
       "@media only screen and (max-width:480px){.bnh1{font-size:22px!important;line-height:28px!important}"
       ".bnlead .bnh1{font-size:27px!important;line-height:33px!important}.bnpad{padding-left:20px!important;padding-right:20px!important}}")

def _head(title):
    return ('<!DOCTYPE html><html lang="en" xmlns="http://www.w3.org/1999/xhtml"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="x-apple-disable-message-reformatting"><meta name="color-scheme" content="dark only"><meta name="supported-color-schemes" content="dark only">'
            f'<title>{E(title)}</title><style>{CSS}</style></head>')

def _wx_link(label, url):
    return f'<a href="{E(url)}" class="bnm" style="font:500 13px/20px {FACE};color:{MU};text-decoration:underline">{E(label)}</a>'

def _network(issue):
    """Network outage report (pt1755u, opt-in). Nothing at all when the reader did not opt in or the data was unavailable."""
    n = issue.get("network")
    if not n or not n.get("head"): return []
    R = [_section("Network status"), _row(_summary(n["head"]), "0 24px")]
    if n.get("rows"):
        R.append('<tr><td style="font-size:0;line-height:10px;height:10px">&nbsp;</td></tr>')
        for r in n["rows"]:
            R.append(_line(r["name"], r["url"], E(r["what"] + (" · " + r["note"] if r.get("note") else ""))))
    R.append(_row("".join(_summary(x) for x in n.get("lines") or []) + button("Open the outage map", n["url"]), "4px 24px 0 24px"))
    return R

def _weather_legacy(issue, w=None):
    """Weather forecast + major weather alerts (pt1754u). Rows only for the parts that have data; never an empty section."""
    try:
        import newsletter_wx as X
    except Exception:
        return []
    w = w or issue.get("weather")
    if not w: return []
    R = []
    if X.has_forecast(w):
        if w.get("fc"):
            fc = w["fc"]; days = fc["days"][:4]
            R.append(_section(f"Weather · {w['label']}"))
            cw = int(100 / max(1, len(days)))
            cells = "".join(
                f'<td valign="top" width="{cw}%" style="padding:14px 6px 14px 0;border-top:1px solid {LINE};text-align:left">'
                f'<div class="bnm" style="font:600 11px/16px {FACE};letter-spacing:1.6px;color:{MU}">{E(d["name"].upper())}</div>'
                + (f'<div class="bnt" style="font:600 24px/30px {FACE};color:{TX};margin-top:4px">{E(X.deg(d.get("hi")))}</div>'
                   f'<div class="bnm" style="font:400 13px/18px {FACE};color:{MU}">{E(X.deg(d.get("lo")))}</div>' if d.get("hi") is not None else
                   f'<div class="bnt" style="font:600 24px/30px {FACE};color:{TX};margin-top:4px">{E(X.deg(d.get("lo")))}</div>'
                   f'<div class="bnm" style="font:400 13px/18px {FACE};color:{MU}">low</div>')
                + (f'<div class="bnx" style="font:400 13px/18px {FACE};color:{BODY};margin-top:4px">{int(d["pop"])}% rain</div>' if d.get("pop") else "")
                + f'<div class="bnm" style="font:400 12px/17px {FACE};color:{DIM};margin-top:4px">{E(d.get("text") or "")}</div></td>' for d in days)
            R.append(_row(f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:14px 0 0 0;table-layout:fixed"><tr>{cells}</tr></table>', "0 24px"))
            det = (_summary(f"{fc.get('detail_name') or 'Now'}: {fc['detail']}") if fc.get("detail") else "")
            R.append(_row(det + f'<div style="margin:12px 0 0 0">{_wx_link("Full forecast from " + fc["src"], fc["url"])}</div>', "0 24px"))
        else:
            R.append(_section("Weather · across the US"))
            R.append('<tr><td style="font-size:0;line-height:10px;height:10px">&nbsp;</td></tr>')
            for x in w["cities"]:
                R.append(_line(f"{x['name']} · {X.temps(x)}", x["url"], E(x.get("text") or "")))
            R.append(_row(f'<div style="margin:12px 0 0 0">{_wx_link("Forecasts from the National Weather Service", "https://www.weather.gov/")}</div>', "0 24px"))
    if X.has_alerts(w):
        R.append(_section("Major weather alerts"))
        R.append('<tr><td style="font-size:0;line-height:10px;height:10px">&nbsp;</td></tr>')
        for a in w["alerts"]:
            ev = f'<span style="color:{RED}">{E(a["event"])}</span>' if a.get("red") else E(a["event"])
            R.append(_row(f'<a href="{E(a["url"])}" class="bnt" style="display:block;padding:14px 0;border-top:1px solid {LINE};text-decoration:none">'
                          f'<span style="display:block;font:500 16px/23px {FACE};color:{TX}">{ev} &middot; your area</span>'
                          f'<span class="bnm" style="display:block;font:400 13px/19px {FACE};color:{MU};margin-top:4px">{E(X.alert_meta(a) or "Active now")} &middot; National Weather Service</span></a>', "0 24px"))
        for g in w["nat_alerts"]:
            ev = f'<span style="color:{RED}">{E(g["event"])}</span>' if g.get("red") else E(g["event"])
            R.append(_row(f'<a href="{E(X.NWS_ALERTS_PAGE)}" class="bnt" style="display:block;padding:14px 0;border-top:1px solid {LINE};text-decoration:none">'
                          f'<span style="display:block;font:500 16px/23px {FACE};color:{TX}">{ev}</span>'
                          f'<span class="bnm" style="display:block;font:400 13px/19px {FACE};color:{MU};margin-top:4px">{E(X.nat_line(g))} &middot; National Weather Service</span></a>', "0 24px"))
        for st in w["storms"]:
            R.append(_line(st["name"], st["url"], E((f"{st['mph']} mph winds &middot; " if st.get("mph") else "")) + "National Hurricane Center"))
    elif X.alerts_quiet(w):
        R.append(_section("Major weather alerts"))
        R.append(_row(_summary(X.quiet_text(w)) + f'<div style="margin:10px 0 0 0">{_wx_link("All active alerts", X.NWS_ALERTS_PAGE)}</div>', "6px 24px 0 24px"))
    return R


# ------------------------------------------------------------------ v5 (Matt, Nov 27 2026): photo section headers + the 24-hour weather strip
_SPOOL = None
def sec_pool():
    """Header photos for Weather (storm/rain/snow/clouds/clear) and Crime near you, from newsletter_sections_pool.json."""
    global _SPOOL
    if _SPOOL is None:
        try:
            import json
            d = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "newsletter_sections_pool.json")))
            _SPOOL = {}
            for im in d.get("images") or []: _SPOOL.setdefault(im["topic"], []).append(im)
        except Exception:
            _SPOOL = {}
    return _SPOOL

def sec_pick(kind, issue, c, lead=None):
    """Section-header photo (weather / crime): the same one-use rule as the dividers (nl_images). -> URL or None (no photo)."""
    import nl_images as NI
    P = sec_pool().get(kind) or sec_pool().get("clouds") or []
    if not P: return None
    try: im = NI.choose(issue, f"section:{kind}", V2._base(c), P, cid=(lead or {}).get("cluster_id"), title=(lead or {}).get("title"), start=issue_no(issue) % len(P))
    except Exception: im = None
    return im["src"] if im else None

def _gap(px): return f'<tr><td style="font-size:0;line-height:{px}px;height:{px}px">&nbsp;</td></tr>'

def _photo_header(kind, label, title, sub, issue, c):
    """Section header: a real photograph that fades into the email's black, with the label, place and one line of context set as live
    text on the fade (so it reads in dark mode, with images off, and with a screen reader)."""
    src = sec_pick(kind, issue, c)
    out = _gap(56)
    if src:
        out += (f'<tr><td style="padding:0;background:{BG}"><img src="{E(src)}" width="{W}" alt="" style="display:block;width:100%;max-width:{W}px;'
                f'height:auto;border:0;outline:none;background:{BG}"></td></tr>')
    pad = "0 24px 6px 24px" if src else "0 24px 6px 24px"
    out += _row(f'<div class="bnm" style="font:600 12px/18px {FACE};letter-spacing:2.4px;color:{MU}">{E(label.upper())}</div>'
                f'<div class="bnt" style="font:600 30px/36px {FACE};letter-spacing:-0.3px;color:{TX};margin:6px 0 0 0">{E(title)}</div>'
                + (f'<div class="bnx" style="font:400 15px/22px {FACE};color:{BODY};margin:6px 0 0 0">{E(sub)}</div>' if sub else ""), pad)
    return out

def _stat(label, big, small):
    return (f'<td valign="top" width="50%" style="padding:16px 12px 16px 0;border-top:1px solid {LINE};text-align:left">'
            f'<div class="bnm" style="font:600 11px/16px {FACE};letter-spacing:1.8px;color:{MU}">{E(label)}</div>'
            f'<div class="bnt" style="font:600 28px/34px {FACE};letter-spacing:-0.3px;color:{TX};margin-top:4px">{E(big)}</div>'
            f'<div class="bnm" style="font:400 13px/19px {FACE};color:{MU};margin-top:2px">{E(small)}</div></td>')

def _verdict_row(v):
    """The storm answer, always shown: either the named warning with its NWS time window, or 'No major storms ...'."""
    bar = RED if v.get("red") else (TX if v["state"] == "storm" else "#3A3C40")
    head = E(v["line"])
    if v["state"] == "storm":
        pre, _, ev = v["line"].partition(": ")
        head = f'{E(pre)}: <span style="color:{RED if v.get("red") else TX}">{E(ev)}</span>'
    det = (f'<a href="{E(v["url"])}" class="bnm" style="color:{MU};text-decoration:none">{E(v["detail"])}</a>' if v.get("detail") else "")
    ah = (f'<div class="bnm" style="font:400 13px/19px {FACE};color:{MU};margin-top:6px">{E(v["ahead"])}</div>' if v.get("ahead") else "")
    return _row('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:18px 0 0 0"><tr>'
                f'<td width="3" bgcolor="{bar}" style="width:3px;background:{bar};font-size:0;line-height:0">&nbsp;</td>'
                f'<td style="padding:2px 0 2px 16px;text-align:left"><div class="bnm" style="font:600 11px/16px {FACE};letter-spacing:1.8px;color:{MU}">STORM CHECK</div>'
                f'<div class="bnt" style="font:600 20px/28px {FACE};color:{TX};margin-top:4px">{head}</div>'
                f'<div class="bnm" style="font:400 13px/19px {FACE};color:{MU};margin-top:4px">{det}</div>{ah}</td></tr></table>', "0 24px")

def weather_facts(w, X):
    """The 24-hour numbers as text (used for the stat tiles, the image alt text and the plain-text part)."""
    hr = w.get("hourly"); o = X.outlook(hr); lab = lambda t: X.hour_label(t)
    rain = (f"{o['pop']}%", f"most likely around {lab(o['pop_t'])}") if o["pop"] >= 20 else \
           ("Dry", f"chance stays under {max(o['pop'], 1)}%" if o["pop"] else "no rain in the forecast")
    wl, wh = o["wind_lo"], o["wind_hi"]
    wind = ("Calm", "light air") if (wh or 0) == 0 else ((f"up to {wh} mph" if not wl else f"{wl}-{wh} mph") if wl != wh else f"{wh} mph", (f"from the {o['dir']} right now" if o["dir"] else "variable direction"))
    hum = (f"{o['rh0']}%", f"{o['rh_lo']}-{o['rh_hi']}% over the day") if o["rh0"] is not None else None
    return {"o": o, "temp": (f"{o['now']}°", f"high {o['hi']}° around {lab(o['hi_t'])}, low {o['lo']}° around {lab(o['lo_t'])}"),
            "rain": rain, "wind": wind, "hum": hum, "tz": hr.get("tzname") or "ET"}

def _local_warning_top(issue, c):
    """One compact row under 'Here's what matters right now' when the reader's own area has an active storm-class NWS alert (Flood,
    Tornado, Severe Thunderstorm, Winter Storm, Hurricane ...). It links to the NWS page; the full storm check stays in the Weather section."""
    w = issue.get("weather")
    if not w or w.get("scope") != "local": return []
    import newsletter_wx as X
    v = X.storm_verdict(w, w.get("lat"), w.get("lon"))
    if not v or v.get("state") != "storm" or not v.get("event"): return []
    where = E(str(w.get("label") or "your area"))
    ev = f'<span style="color:{RED}">{E(v["event"])}</span>' if v.get("red") else E(v["event"])
    return [_row(f'<a href="{E(v["url"])}" class="bnt" style="display:block;padding:16px 0 4px 0;border-top:1px solid {LINE};text-decoration:none">'
                 f'<span class="bnm" style="display:block;font:600 12px/18px {FACE};letter-spacing:2.4px;color:{MU}">NEAR YOU NOW</span>'
                 f'<span style="display:block;font:700 18px/26px {FACE};color:{TX};margin-top:6px">{ev} for {where}</span>'
                 f'<span class="bnm" style="display:block;font:400 13px/19px {FACE};color:{MU};margin-top:4px">{E(v.get("detail") or "National Weather Service")}</span></a>', "8px 24px 0 24px")]

def _weather(issue, c=None):
    """Weather section (v5). Local US reader with an hourly forecast: photo header, storm verdict, four live-text tiles, the 24-hour strip.
    Anything else (national overview, non-US, hourly feed down) keeps the previous layout under a photo header, never an empty section."""
    try:
        import newsletter_wx as X
    except Exception:
        return []
    w = issue.get("weather")
    if not w: return []
    c = c or {}
    hr = w.get("hourly")
    v = None
    if hr and w.get("scope") == "local":
        try: v = X.storm_verdict(w, w.get("lat"), w.get("lon"))
        except Exception: v = None
    if not (hr and v and X.has_forecast(w)):
        body = _weather_legacy(issue, w)
        if not body: return []
        kind = X.sky_kind(hr, w.get("alerts") or []) if hr else ("storm" if X.has_alerts(w) else "clouds")
        return [_photo_header(kind, "Weather", w["label"] if w.get("scope") == "local" else "Across the United States",
                              "Forecast and major alerts from the National Weather Service", issue, c)] + body
    F = weather_facts(w, X)
    kind = X.sky_kind(hr, w.get("alerts") or [])
    R = [_photo_header(kind, "Weather", w["label"], f"Next 24 hours · National Weather Service · times in {F['tz']}", issue, c)]
    R.append(_verdict_row(v))
    tiles = [("TEMPERATURE", *F["temp"]), ("CHANCE OF RAIN", *F["rain"]), ("WIND", *F["wind"])] + ([("HUMIDITY", *F["hum"])] if F["hum"] else [])
    rows = ""
    for i in range(0, len(tiles), 2):
        pair = tiles[i:i + 2]
        rows += "<tr>" + "".join(_stat(*t) for t in pair) + ("" if len(pair) == 2 else '<td width="50%">&nbsp;</td>') + "</tr>"
    R.append(_row(f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:20px 0 0 0;table-layout:fixed">{rows}</table>', "0 24px"))
    try:
        import nlwx
        ser = nlwx.series_from_hours(hr, w.get("alerts") or [])
        u = nlwx.url(ser, V2._base(c))
        if u:   # Dec 2: never ship an <img> the server cannot draw (bad signature, bad series, drawing error): serve it to ourselves first
            import urllib.parse as _up
            code, body, _ct = nlwx.handle_get(_up.urlparse(u).path)
            if code != 200 or not body[:8] == b"\x89PNG\r\n\x1a\n": u = None
        if not u and isinstance(c, dict): u = c.get("_wx_preview_url")
    except Exception:
        u = None
    if u:
        o = F["o"]; alt = (f"Hour-by-hour chart for the next 24 hours in {w['label']}: {F['temp'][0]} now, {F['temp'][1]}; chance of rain {F['rain'][0]} ({F['rain'][1]}); "
                           f"wind {F['wind'][0]}, {F['wind'][1]}; humidity {F['hum'][1] if F['hum'] else 'n/a'}.")
        R.append(_row(f'<img src="{E(u)}" width="{W - 48}" alt="{E(alt)}" style="display:block;width:100%;max-width:{W - 48}px;height:auto;border:0;outline:none;'
                      f'background:{SURF};border-radius:10px;margin:18px 0 0 0;color:{MU};font:400 14px/20px {FACE}">', "0 24px"))
    R.append(_row(f'<div style="margin:14px 0 0 0">{_wx_link("Full forecast from " + hr["src"], hr["url"])}</div>', "0 24px"))
    if w.get("nat_alerts") or w.get("storms"):
        R.append(_section("Elsewhere in the US"))
        R.append(_gap(10))
        for g in w.get("nat_alerts") or []:
            ev = f'<span style="color:{RED}">{E(g["event"])}</span>' if g.get("red") else E(g["event"])
            R.append(_row(f'<a href="{E(X.NWS_ALERTS_PAGE)}" class="bnt" style="display:block;padding:14px 0;border-top:1px solid {LINE};text-decoration:none">'
                          f'<span style="display:block;font:500 16px/23px {FACE};color:{TX}">{ev}</span>'
                          f'<span class="bnm" style="display:block;font:400 13px/19px {FACE};color:{MU};margin-top:4px">{E(X.nat_line(g))} &middot; National Weather Service</span></a>', "0 24px"))
        for st in w.get("storms") or []:
            R.append(_line(st["name"], st["url"], E((f"{st['mph']} mph winds &middot; " if st.get("mph") else "")) + "National Hurricane Center"))
    return R

def _crime_rates(rt):
    """Violent and property crime per 100,000 as two small native bar groups (county, state, US). Real FBI figures from crime.brief_for only."""
    if not rt: return ""
    out = ""
    for key, lab in (("v", "VIOLENT CRIME"), ("p", "PROPERTY CRIME")):
        rows = [(r["name"], r.get(key)) for r in rt if r.get(key) is not None]
        if len(rows) < 2: continue
        mx = max(v for _, v in rows) or 1
        cells = ""
        for i, (nm, val) in enumerate(rows):
            wpx = max(3, int(round(100 * val / mx)))
            # Apple Mail dark mode re-maps near-white bgcolor cells to near-black (the white county bar vanished on black, Nov 28 brief).
            # Every bar is a mid-tone, so no remap flips it: county = brand blue, state = light grey-blue, US = mid grey.
            col = "#4C9BFF" if i == 0 else ("#8E8E93" if i == 1 else "#5B5E64")
            cells += (f'<tr><td width="34%" style="padding:5px 10px 5px 0;font:500 13px/18px {FACE};color:{BODY};text-align:left" class="bnx">{E(nm)}</td>'
                      f'<td style="padding:5px 0;text-align:left"><table role="presentation" width="{wpx}%" cellpadding="0" cellspacing="0" border="0"><tr>'
                      f'<td height="10" bgcolor="{col}" style="height:10px;background-color:{col};font-size:0;line-height:0;border-radius:5px;mso-line-height-rule:exactly">&nbsp;</td></tr></table></td>'
                      f'<td width="58" style="padding:5px 0 5px 8px;font:600 13px/18px {FACE};color:{TX};text-align:right" class="bnt">{val:,.0f}</td></tr>')
        out += (f'<div class="bnm" style="font:600 11px/16px {FACE};letter-spacing:1.8px;color:{MU};margin:20px 0 6px 0">{lab} &middot; PER 100,000 PEOPLE</div>'
                f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="table-layout:fixed">{cells}</table>')
    return out

def _crime_items(cr, c, N, at=None):
    """Up to 5 real incident rows, newest first, only from the last cr["fresh_hours"] (24 h, widened to 48 h only to reach the 3-story floor; newsletter._subscriber_crime already
    filters, this is the second check). Matt t187u, Dec 1 2026: Nov 9-22 headlines went out as "Crime near you"; never again."""
    from datetime import datetime, timezone
    try:
        import crime_news as _CN; _d = _CN.fmt_date
    except Exception:
        _d = lambda x: str(x)[:10]
    now = (at or datetime.now(timezone.utc)).astimezone(timezone.utc); rows = []
    for x in (cr.get("items") or []):
        if not x.get("title"): continue
        url = x.get("url") or (N.wire_url(x["cluster_id"], c=c) if x.get("cluster_id") else None)
        if not url: continue
        try: age = (now - datetime.fromisoformat(str(x.get("date"))).astimezone(timezone.utc)).total_seconds() / 3600
        except Exception: age = 999
        if age > float(cr.get("fresh_hours") or 72) or age < -0.5: continue
        meta = f'{E(_d(x.get("date")))} &middot; {E(x.get("place") or "")} &middot; {E(x.get("source") or "")}'.replace(" &middot;  &middot;", " &middot;")
        tier = {"local": 0, "region": 1, "national": 2, "world": 3}.get(x.get("tier"), 0)
        rows.append((tier, age > 48, age > 24 * 7, age, dict(x, url=url, meta=meta)))
    rows.sort(key=lambda r: r[:4])   # the subscriber's own area first, then the region, the country, the world; newest first inside a tier
    return [r[4] for r in rows][:5]

def _crime(issue, c, N):
    cr = issue["crime"]
    yr = ((cr.get("rates") or [{}])[0].get("year"))
    R = [_photo_header("crime", "Crime near you" if not cr.get("global") else "Crime worldwide", cr["label"],
                       ("Major crime stories from the wire" if cr.get("global") else "Local police and news reports" + (f", plus FBI figures for {yr}" if yr else "")), issue, c)]
    its = _crime_items(cr, c, N, at=issue.get("end"))
    R.append(_gap(12))
    if its:
        for x in its:
            R.append(_line(N._cut(x["title"], 140), x["url"], x["meta"]))
    else:
        R.append(_row(f'<p class="bnx" style="margin:0;padding:14px 0;border-top:1px solid {LINE};font:400 16px/25px {FACE};color:{BODY};text-align:left">'
                      + E(cr.get("empty_line") or f"No reported incidents in the last {int(cr.get('fresh_hours') or 72)} hours from local police and news sources.") + '</p>', "0 24px"))
    rates = _crime_rates(cr.get("rates"))
    lines = "".join(_summary(x) for x in cr["lines"][:(0 if rates else 2 if its else 3)])
    R.append(_row(rates + lines + button("See the numbers" if not cr.get("global") else "Crime map", cr["url"]), "14px 24px 0 24px"))
    return R

def render(issue, links, c):
    """-> (subject, html, text), same contract as newsletter.render."""
    N = _N(); subj = N.subject_for(issue); camp = f"{issue.get('slot') or 'brief'}-{issue['end'].astimezone(N.ET).strftime('%Y-%m-%d')}"
    N._number_map(issue)
    refs = V2.Refs(); B = [_masthead(issue, c)]
    items = V2._story_items(issue)
    need = c.get("min_brief_stories"); need = 7 if need is None else int(need)
    top = V2.top_stories(issue, max(3, need))   # Dec 3 2026 (Matt): the top section carries the day's seven, not three
    seen = set()
    if issue.get("notes_lead"):   # analyst-notes lead: the actual paragraph under "Here's what matters right now"
        B.append(_row(_headline(N.MATTERS) + _summary(issue["notes_lead"]), "0 24px 24px 24px"))
    B.append(_top_list(top, c, first=True))
    try: B.extend(_local_warning_top(issue, c))   # Dec 3 2026: a live Flood Warning for the reader's own area never waits for the weather section
    except Exception as ex: N.log(f"local warning row skipped: {type(ex).__name__}: {ex}"[:300], "qa")
    for lab, key in ((f"Near you &middot; {issue.get('loc_label') or 'your area'}", "near"), ("Stories you follow", "follow")):
        rows = [it for it in (issue.get(key) or []) if it.get("cluster_id") and it.get("cluster_id") not in seen]
        if not rows: continue
        B.append(_row(f'<div class="bnm" style="font:600 12px/18px {FACE};letter-spacing:2.4px;color:{MU}">{lab.upper()}</div>', "48px 24px 0 24px"))
        for it in rows:
            seen.add(it.get("cluster_id")); B.append(story(it, c, refs))
    feats = []
    for f_ in issue.get("featured") or []:
        feats.append(dict({"cluster_id": f_["cluster_id"], "title": f_["title"], "display_title": f_["title"], "rank": None, "where": "",
                           "category": f_.get("category")}, _feat=f_))
    groups = V2.grouped(issue, [it for it in items if it.get("cluster_id") not in seen] + feats)
    if not groups:
        B.append(_row(button("Open the live wire", V2._base(c) + "/wire"), "24px 24px 0 24px"))   # no "quiet window" copy (Matt t456u); ensure_top_stories makes this branch unreachable in practice
    for gi, (g, its) in enumerate(groups):
        kept = []
        for it in its:
            f_ = it.get("_feat")
            url = (f_.get("url") if f_ else None) or (N.wire_url(it["cluster_id"], c=c) if it.get("cluster_id") else None)
            if not url: continue
            kept.append((it, url, f_))
        if not kept: continue
        B.append(_divider(g, issue, c, url=kept[0][1], lead=kept[0][0]))
        for k, (it, url, f_) in enumerate(kept):
            seen.add(it.get("cluster_id"))
            if f_: B.append(story(it, c, refs, url=url, head=f_["title"], text=f_.get("text") or "", first=k == 0, big=gi == 0 and k == 0))
            else: B.append(story(it, c, refs, url=url, first=k == 0, big=gi == 0 and k == 0))
    try: B.extend(_weather(issue, c))
    except Exception as ex: N.log(f"weather section skipped: {type(ex).__name__}: {ex}"[:300], "qa")
    try: B.extend(_network(issue))
    except Exception as ex: N.log(f"network section skipped: {type(ex).__name__}: {ex}"[:300], "qa")
    if issue.get("crime"):
        try: B.extend(_crime(issue, c, N))
        except Exception as ex: N.log(f"crime section skipped: {type(ex).__name__}: {ex}"[:300], "qa")
    others = [it for it in issue.get("developing") or [] if not it.get("lead") and it.get("cluster_id") and it.get("cluster_id") not in seen]
    wl = [it for it in (issue.get("watchlist") or []) if it.get("cluster_id")]
    if others or wl:
        B.append(_section("Also on the wire"))   # short list, no divider image
        B.append('<tr><td style="font-size:0;line-height:14px;height:14px">&nbsp;</td></tr>')
        for it in others:
            rk = int(it.get("rank") or 0)
            B.append(_line(N._cut(it["title"], 140), N.wire_url(it["cluster_id"], c=c),
                           f'<span style="color:{rank_col(rk)}">Rank {rk}</span> &middot; first logged {E(N.fmt_et(it.get("first_seen")))}'))
        for it in wl:
            B.append(_line(N._cut(it["title"], 140), N.wire_url(it["cluster_id"], c=c), f'Unconfirmed &middot; {E(N.fmt_et(it.get("first_seen")))}'))
    why = f"You get this because you confirmed a subscription to the {N.BRAND} newsletter. Change how often it arrives, or turn off breaking alerts, under Manage subscription."
    pool = N._story_pool(issue)
    pre = (N.card_headline(pool[0]) + (f" + {len(pool) - 1} more." if len(pool) > 1 else "")) if pool else N.MATTERS
    html_ = (_head(subj) + f'<body bgcolor="{BG}" class="bnb body" style="margin:0;padding:0;background:{BG};color:{TX};-webkit-text-size-adjust:100%">'
             f'<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:{BG}">{E(pre)}&#847;&zwnj;&nbsp;&#847;&zwnj;&nbsp;&#847;&zwnj;&nbsp;</div>'
             f'<table role="presentation" class="bnb" bgcolor="{BG}" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{BG}"><tr><td bgcolor="{BG}" align="center" style="padding:0;background:{BG}">'
             '<!--[if mso]><table role="presentation" width="600" align="center" cellpadding="0" cellspacing="0" border="0"><tr><td><![endif]-->'
             f'<table role="presentation" class="bnb" bgcolor="{BG}" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:{W}px;background:{BG};font-family:{FACE};color:{TX};text-align:left">'
             + "".join(x for x in B if x) + _footer(links, c, why) + '</table><!--[if mso]></td></tr></table><![endif]--></td></tr></table></body></html>')
    text = V2.text_part(issue, links, c, subj, why, None, None, refs).replace(N.TAGLINE, TAGLINE)
    text = text.replace(f"{N.BRAND} · {TAGLINE}", f"{WORDMARK} · {TAGLINE}") + f"\nImage credits: {V2._base(c)}/credits\n"
    return (subj,) + N.utm_tag(html_, text, camp)

def render_breaking(items, links, at, c):
    """Breaking alert in the same v4 layout as the 7 AM / 7 PM issue (Matt, Nov 21 2026 6:39 PM ET). -> (subject, html, text).
    items: item_of() dicts (rank 7+, 2+ independent sources) that already passed the story-brief hold in newsletter.run_breaking.
    Same masthead, story cards, outlined button and footer controls as the brief; red only for the rank line (all breaking items are 7+)."""
    N = _N(); refs = V2.Refs(); base = V2._base(c)
    shell = {"main": items, "notable": [], "updates": [], "follow": [], "politics": [], "near": [], "watchlist": [],
             "start": at - N.timedelta(hours=6), "end": at, "slot": "breaking"}
    N._attach_analysis(shell, at, c)   # the desk / analyst what-happened line becomes each card's summary, as in the brief
    top = items[0]; d = at.astimezone(N.ET).strftime("%b %-d")
    subj = f"Breaking Alert, {d}: {N._subject_title(N.card_headline(top), 72)}" + (f" + {len(items) - 1} more" if len(items) > 1 else "")
    when = N.fmt_et(at)
    B = [_row(f'<a href="{E(base)}/" class="bnt" style="font:600 22px/26px {FACE};letter-spacing:-0.2px;color:{TX};text-decoration:none">{WORDMARK}</a>'
              f'<div class="bnm" style="font:400 13px/18px {FACE};letter-spacing:1.8px;color:{MU};margin:6px 0 0 0">{TAGLINE.upper()}</div>'
              f'<div class="bnm" style="font:400 13px/18px {FACE};letter-spacing:1.8px;color:{DIM};margin:22px 0 0 0">BREAKING ALERT &middot; {E(when.upper())}</div>',
              "36px 24px 28px 24px")]
    for k, it in enumerate(items):
        B.append(story(it, c, refs, first=k == 0, big=k == 0))
    b = c.get("breaking") or {}
    B.append(_row(_summary(f"Why you got this: it is ranked 7 or higher and confirmed by 2 or more independent sources, and its full brief is live on the story page. "
                           f"Breaking alerts are rare: at most one every {b.get('min_gap_hours', 3)} hours and {b.get('max_per_day', 3)} a day. Your regular briefs continue as usual."),
                  "36px 24px 0 24px"))
    why = f"You get breaking alerts because you subscribed to the {N.BRAND} newsletter. Turn them off with Stop breaking alerts or under Manage subscription."
    pre = N.card_headline(top) + (f" + {len(items) - 1} more." if len(items) > 1 else "")
    html_ = (_head(subj) + f'<body bgcolor="{BG}" class="bnb body" style="margin:0;padding:0;background:{BG};color:{TX};-webkit-text-size-adjust:100%">'
             f'<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:{BG}">{E(pre)}&#847;&zwnj;&nbsp;&#847;&zwnj;&nbsp;&#847;&zwnj;&nbsp;</div>'
             f'<table role="presentation" class="bnb" bgcolor="{BG}" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{BG}"><tr><td bgcolor="{BG}" align="center" style="padding:0;background:{BG}">'
             '<!--[if mso]><table role="presentation" width="600" align="center" cellpadding="0" cellspacing="0" border="0"><tr><td><![endif]-->'
             f'<table role="presentation" class="bnb" bgcolor="{BG}" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:{W}px;background:{BG};font-family:{FACE};color:{TX};text-align:left">'
             + "".join(x for x in B if x) + _footer(links, c, why) + '</table><!--[if mso]></td></tr></table><![endif]--></td></tr></table></body></html>')
    addr, _ = N._addr(c)
    T = [f"{WORDMARK} · {TAGLINE}", f"Breaking alert · {when}", ""]
    for i, it in enumerate(items, 1):
        rk = int(it.get("rank") or 0)
        T += [f"{i}. {N.card_headline(it)}", f"   Rank {rk}" + (f" · {it.get('where')}" if it.get("where") else "")]
        s = V2.summary(it)
        if s: T.append(f"   {s}")
        T += [f"   Read the full story: {N.wire_url(it['cluster_id'], c=c)}", ""]
    T += ["Why you got this: ranked 7 or higher, confirmed by 2 or more independent sources, full brief live on the story page.", "",
          why, "--", f"{N.BRAND} · {addr or base}"] + N.footer_buttons_text(links)
    return (subj,) + N.utm_tag(html_, "\n".join(T), f"breaking-{at.astimezone(N.ET).strftime('%Y-%m-%d')}")
