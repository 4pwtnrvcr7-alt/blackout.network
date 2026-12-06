"""Story v4 PREVIEW (Dec 3 2026, Matt t463u): a redesigned, more visual story page, served only at /preview/story/<id>.

The live /wire/<id> page (story.py / wire_v2.py / story_v3.py) is not touched. This route is noindex (meta robots and an
X-Robots-Tag header) and unlinked. Kill switch: BN_STORY_V4_PREVIEW=0 makes the route 404.

Only real story data is shown; a module without data is left out:
  * the story row (story.load: title, summary/brief, rank, category, place, coordinates, times, outlets and links)
  * the Wire pool row (tags, Post on X intent) when the timeline pool is in memory
  * a desk / writer brief when one exists (story_v3.note_for)
  * for National Weather Service alerts: the official alert record from api.weather.gov (public domain): polygon, issuing
    office, hazard, source, impact, storm motion, hail size, instructions. Cached 30 min, 3.5 s timeout, preview only.
  * hero media: NEXRAD radar at the alert's issue time (Iowa Environmental Mesonet archive tiles) for NWS alerts with a polygon;
    else the story's licensed photo from cards.db (story_photo.has_photo); else the site's Earth-from-orbit still.
"""
from __future__ import annotations
import html, json, os, re, threading, time, urllib.request
from datetime import datetime, timezone, timedelta

try:
    from zoneinfo import ZoneInfo
    ETZ = ZoneInfo("America/New_York")
except Exception:  # pragma: no cover
    ETZ = timezone(timedelta(hours=-5))

E = lambda s: html.escape(str(s if s is not None else ""), quote=True)
ID_RE = re.compile(r"^/preview/story/([0-9a-f]{16}|h-[0-9a-f]{6,40})(/photo\.jpg)?/?$")
RANK_NAMES = {0: "Noise", 1: "Low", 2: "Low", 3: "Minor", 4: "Elevated", 5: "Notable", 6: "Serious",
              7: "Major", 8: "Severe", 9: "Critical", 10: "Catastrophic"}
CAT_LABEL = {"weather": "Weather", "natural disaster": "Natural disaster", "crime": "Crime", "conflict": "Conflict",
             "war/conflict": "Conflict", "politics": "Politics", "political": "Politics", "disease": "Health", "health": "Health",
             "cyber": "Cyber", "financial": "Markets", "markets": "Markets", "space": "Space", "infra": "Infrastructure"}
EARTH = "/bnt/media/planet-d.jpg"
ROBOTS = {"X-Robots-Tag": "noindex, nofollow, noarchive", "Cache-Control": "no-store"}


def on():
    return os.environ.get("BN_STORY_V4_PREVIEW", "1") != "0"


def live_on():
    """Dec 4 2026 (Matt pt497u "All over"): /wire/<id> serves this layout. BN_STORY_V4_LIVE=0 = the previous story page (kill switch);
    ?layout=classic on one URL shows the previous page too. Any error in this module also falls back to the previous page."""
    return os.environ.get("BN_STORY_V4_LIVE", "1") != "0"


class Gone(Exception):
    """headline_quality says this story must not be published (a photo caption as its title): same 410 as the previous page."""


# ------------------------------------------------------------------ time helpers
def _dt(ts):
    if not ts: return None
    try:
        d = datetime.fromisoformat(str(ts).strip().replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except Exception:
        return None

def et_time(d):
    return d.astimezone(ETZ).strftime("%-I:%M %p") if d else ""

def et_full(d):
    return d.astimezone(ETZ).strftime("%b %-d, %-I:%M %p") + " ET" if d else ""

def iso(d):
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if d else ""


# ------------------------------------------------------------------ data
def _pool_row(cid):
    try:
        import wire_timeline as WT
        for it in list(WT._POOL.get("items") or []):
            if it and str(it.get("id")) == cid: return it
    except Exception:
        pass
    return {}

def _pool_items():
    try:
        import wire_timeline as WT
        return [it for it in list(WT._POOL.get("items") or []) if it and not it.get("a")]
    except Exception:
        return []

def _note(cid):
    """Brief for the page. Same precedence as the previous page (story_report.render): a Story v3 brief, then the pushed desk brief /
    analyst note (story_reports.json 'notes', by cluster id or by the builder's alias), and only then the instant automatic write-up."""
    try:
        import story_v3 as V3
        n = V3._load_v3().get(cid)
        if isinstance(n, dict): return n
    except Exception:
        pass
    try:
        import story_report as SR
        R = SR.reports() or {}
        notes = R.get("notes") or {}
        n = notes.get(cid) or notes.get((R.get("alias") or {}).get(cid) or "")
        if isinstance(n, dict) and n: return n
    except Exception:
        pass
    try:
        import story_v3 as V3
        n = V3.note_for(cid)
        return n if isinstance(n, dict) else {}
    except Exception:
        return {}

_ABBR = re.compile(r"(?:\b(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|No|Nos|Mr|Mrs|Ms|Dr|St|Gen|Sen|Rep|Lt|Col|Sgt|Capt|Gov|Pres|Mt|vs|Inc|Co|Corp|Ltd|approx|Approx|ca|cf|al|etc|Jr|Sr|Prof|Rev|Ave|Blvd|Rd|Fig|Vol|pp)|\bU\.S|\bU\.K|\bU\.N|\ba\.m|\bp\.m|\bA\.M|\bP\.M)\.$")
_GENERIC_DEK = re.compile(r"^A (low|medium|high)-risk story\b", re.I)

def _brief_sents(text):
    """Sentences of a desk brief for display: like _sentences, but never splits after Dec. / U.S. / Mr. / approx. and the like."""
    out = []
    for x in re.split(r"(?<=[.!?])\s+", _clean(text)):
        x = x.strip()
        if not x: continue
        if out and (_ABBR.search(out[-1]) or len(out[-1]) <= 3 or re.match(r"^[\d(\-+]", x) or x[:1].islower()):
            out[-1] += " " + x
        else:
            out.append(x)
    return out

def _brief_beats(text):
    """The full desk brief as beats: the first sentence stands alone as the lede, the rest in groups of two. Nothing is dropped."""
    ss = _brief_sents(text)
    if not ss: return []
    return [ss[0]] + [" ".join(ss[i:i + 2]) for i in range(1, len(ss), 2)]


def _is_generic_dek(s):
    """The automatic writer filler ('A low-risk story in X, from the reports we track.') is not a lead."""
    return bool(_GENERIC_DEK.search(_clean(s) or ""))


def _norm_txt(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _nws_desc_remainder(desc, already):
    """Sentences from the official NWS description that are not already in the story body. Nothing is cut mid-sentence."""
    if not desc: return []
    # NWS products use KEY...value and wrapped lines. Collapse those into readable sentences.
    raw = re.sub(r"\n+", " ", desc)
    raw = re.sub(r"\s*\*\s*", " ", raw)
    raw = re.sub(r"\b(HAZARD|SOURCE|IMPACT|WHAT|WHERE|WHEN|IMPACTS)\s*\.\.\.+", r"\1: ", raw, flags=re.I)
    raw = re.sub(r"Locations impacted include\.\.\.+", "Places in the warned area include ", raw, flags=re.I)
    raw = re.sub(r"\s+", " ", raw).strip()
    have = _norm_txt(" ".join(already))
    out = []
    for s in _brief_sents(raw):
        n = _norm_txt(s)
        if len(n) < 20: continue
        if n in have or (len(n) > 40 and n[:40] in have) or (len(n) > 40 and n[-40:] in have):
            continue
        # "HAZARD: Damaging tornado" when the story already said "The main threats: damaging tornado."
        m = re.match(r"^(hazard|source|impact|what|where|when|impacts) (.+)$", n)
        if m and _norm_txt(m.group(2)) in have:
            continue
        toks = [w for w in n.split() if len(w) > 3]
        if toks and (sum(1 for w in toks if w in have) / len(toks)) >= 0.72:
            continue
        s = re.sub(r"^(HAZARD|SOURCE|IMPACT|WHAT|WHERE|WHEN|IMPACTS):\s*", "", s, flags=re.I)
        if s and s[0].islower(): s = s[0].upper() + s[1:]
        out.append(s)
        have += " " + n
    return out


def _nws_prose(nws, dek=""):
    """Full NWS story text: issued lead, observations, hazards, remainder of the official description, end time, places."""
    prose = []
    snd = re.sub(r"^NWS\s+", "", (nws or {}).get("sender") or "").strip()
    if snd and nws.get("sent") and nws.get("event"):
        prose.append(f'The National Weather Service office in {snd} issued a {nws["event"]} at {et_time(nws["sent"])} ET'
                     + (f' for {nws["area"]}.' if nws.get("area") else "."))
    if nws.get("obs_what") and nws.get("obs_where") and not (dek or "").startswith("At "):
        line = f'{nws["obs_what"][0].upper()}{nws["obs_what"][1:]} was located {nws["obs_where"]} at {nws["obs_time"]}'
        if nws.get("move_dir") and nws.get("move_mph"):
            line += f', moving {nws["move_dir"]} at {nws["move_mph"]} mph'
        prose.append(line + ".")
    if nws.get("hazard"): prose.append(f'The main threats: {nws["hazard"].rstrip(".").lower()}.')
    if nws.get("ends") and nws.get("sent"):
        past = nws["ends"] <= datetime.now(timezone.utc)
        prose.append(f'The {(nws.get("event") or "alert").lower()} {"was set to run" if past else "runs"} until {et_time(nws["ends"])} ET unless the NWS extended or cancelled it.')
    if nws.get("b_what") and nws["b_what"] not in " ".join(prose): prose.append(nws["b_what"])
    if nws.get("places"): prose.append(f"Places in the warned area include {nws['places']}.")
    prose.extend(_nws_desc_remainder(nws.get("description") or "", prose))
    return [p for p in prose if p]


def _ell(t):
    return bool(re.search(r"(?:\u2026|\.{3,})\s*$", (t or "").strip()))


def _what_full(brief):
    """The WHAT: text of a brief with its closing punctuation / ellipsis kept (story._what strips both, which hides a feed-truncated sentence)."""
    m = re.search(r"WHAT:\s*(.*?)\s*(?:WHERE:|WHEN:|CONFIDENCE:|$)", brief or "", re.S)
    if not m: return ""
    return re.sub(r"\s+", " ", re.sub(r"\s*\[[^\[\]]{2,200}\]", "", m.group(1))).strip()


def _desk_prose(note, summ="", what="", dek="", what_raw=""):
    """The full desk / writer / scanner story text. Never a sentence cap; abbreviation-safe splits only.
    A scanner / feed fallback text that the source cut off mid-sentence keeps a cut marker so _finish_prose can drop the fragment."""
    note = note or {}
    st_ = note.get("story") if isinstance(note.get("story"), dict) else {}
    secs_ = st_.get("sections") if isinstance(st_.get("sections"), dict) else {}
    wh = (secs_.get("happened") or note.get("what_happened") or "").strip()
    prose = _brief_beats(wh) if wh else []
    cut = _ell(wh) if wh else False
    bg = (secs_.get("background") or "").strip()
    if bg and _norm_txt(bg) not in _norm_txt(" ".join(prose)):
        prose.extend(_brief_beats(bg)); cut = _ell(bg)
    try:
        import press_release as _PR
        _is_cut = _PR.is_cut
    except Exception:
        _is_cut = _ell
    if not prose and summ and _clean(summ) != _clean(dek) and not _is_generic_dek(summ):
        prose.extend(_brief_beats(summ)); cut = _is_cut(summ)
    if not prose and what:
        raw = what_raw or what
        prose.extend(x for x in _brief_sents(_clean(raw if not _ell(raw) else raw.rstrip(". \u2026"))) if _norm_txt(x) not in (_norm_txt(dek), _norm_txt(what[:20])))
        cut = _is_cut(raw)
    prose = [p for p in prose if p]
    if prose and cut and not _ell(prose[-1]):
        prose[-1] = prose[-1].rstrip() + "\u2026"
    return _finish_prose(prose)


def _finish_prose(prose):
    """Display clean-up for the story text: datelines and wire boilerplate gone, a feed-truncated tail dropped, so no beat ends mid-sentence."""
    try:
        import press_release as PR
    except Exception:
        return [p for p in prose if p]
    out = []
    for p in prose:
        p = PR.strip_dateline(p or "")
        if not p: continue
        if _ell(p):
            p = PR.complete(p)
        if p: out.append(p)
    if out and not re.search(r"[.!?][\"'\u201d\u2019)\]]*$", out[-1]):
        out[-1] = out[-1].rstrip() + "."        # story._what strips the closing period of a complete brief
    return out


def _lead_dek(prose, dek, why=""):
    """Dek under the headline is always this story's lead (who, what, when, where).
    A near-duplicate's dek / why_it_matters must not appear under the headline."""
    lead = (prose[0] if prose else "") or ""
    if lead:
        return lead
    dek = _clean(dek or "")
    try:
        import press_release as PR
        if PR.is_cut(dek): dek = PR.complete(dek)
    except Exception:
        pass
    if dek and not _is_generic_dek(dek):
        return dek
    return ""


def _place(title, loc):
    try:
        import geo
        return _long_place(geo.place_label(title or "", loc or "") or loc or "")
    except Exception:
        return _long_place(loc or "")


def _long_place(lab):
    """'Rochester, NY, USA' -> 'Rochester, New York, USA' (Matt t527u: the story page spells the state out)."""
    lab = (lab or "").strip()
    m = re.match(r"^(.*?),\s*([A-Z]{2}),\s*(USA|United States)$", lab)
    if m and m.group(2) in _ST:
        st = "Washington, D.C." if m.group(2) == "DC" else _ST[m.group(2)]
        return f"{m.group(1)}, {st}, USA" if m.group(2) != "DC" else f"{m.group(1)}, D.C., USA"
    return lab


_DPLACE = {}
def map_story_href(cid):
    """Same Heat Map deep link x7 posts: /map?story=<id>&s=x flies to the pin and opens the card (map3.js storyDeepLink)."""
    import urllib.parse
    return "/map?story=%s&s=x" % urllib.parse.quote(str(cid), safe="-_")


def has_map_location(lat=None, lon=None, place=""):
    """True when the story has coordinates or a resolved Where (not empty, not 'Not listed')."""
    p = " ".join(str(place or "").split())
    if p and p.lower() != "not listed":
        return True
    try:
        la, lo = float(lat), float(lon)
    except (TypeError, ValueError):
        return False
    return abs(la) <= 90 and abs(lo) <= 180 and not (abs(la) < 0.01 and abs(lo) < 0.01)


def _derive_place(cid, title, texts, src=""):
    """The place a story names when its stored place is empty: headline, dek, dateline, body (hub_place.locate: strict word-boundary,
    anti-false-positive rules). -> {'label', 'lat', 'lon'} or None."""
    if cid in _DPLACE: return _DPLACE[cid]
    g = None
    try:
        import hub_place as HP
        body = " ".join(str(x) for x in texts if x)[:2400]
        g = HP.locate(title or "", body, "", src or "")
        if not g or not g.get("label") or g["label"] == "Global": g = None
    except Exception:
        g = None
    if len(_DPLACE) > 3000: _DPLACE.clear()
    _DPLACE[cid] = g
    return g

def _geocode(loc):
    """Coordinates for a place name from the offline gazetteer (no network). -> (lat, lon, precision) or None."""
    if not loc: return None
    try:
        import geo
        ch = geo.choose(geo.extract(loc, trust=True))[0]
        if not ch: return None
        lvl = ch.get("level")
        if lvl == "city" and ch.get("city"):
            return float(ch["city"]["lat"]), float(ch["city"]["lon"]), "city"
        if lvl in ("state", "country"):
            c = geo.admin_centroid(a1=ch.get("a1")) if lvl == "state" else None
            if c and c.get("lat") is not None: return float(c["lat"]), float(c["lon"]), "state"
    except Exception:
        return None
    return None


# ------------------------------------------------------------------ National Weather Service alert record
_NWS = {}
_NWS_LOCK = threading.Lock()

def nws_url(links):
    for l in links or []:
        u = str((l or {}).get("url") or "")
        if re.match(r"^https://api\.weather\.gov/alerts/[A-Za-z0-9:._\-]+$", u): return u
    return ""

def nws_fetch(url):
    if not url: return None
    now = time.time()
    with _NWS_LOCK:
        hit = _NWS.get(url)
        if hit and now - hit[0] < 1800: return hit[1]
    data = None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "BLACKOUTNETWORK story preview (https://blackout.network; hello@blackout.network)",
                                                   "Accept": "application/geo+json"})
        with urllib.request.urlopen(req, timeout=3.5) as r:
            data = json.loads(r.read(2_000_000).decode("utf-8"))
    except Exception:
        data = None
    with _NWS_LOCK:
        if len(_NWS) > 300: _NWS.clear()
        _NWS[url] = (now, data)
    return data

def _clean(s):
    s = re.sub(r"\s+", " ", s or "").strip()
    try:   # Dec 4 2026 (Matt t527u/t528u): no "ROCHESTER, N.Y., Dec. 4, 2026 /PRNewswire/ --" or "(AP) --" in display text
        import press_release as _PR
        s = _PR.strip_dateline(s)
    except Exception:
        pass
    s = re.sub(r"\.\.\.+$", "", s).strip()
    return s

def _sentences(s):
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+", _clean(s)) if len(x.strip()) > 3]

def _p1(p, k):
    v = (p.get("parameters") or {}).get(k)
    return str(v[0]) if isinstance(v, list) and v else ""

_DIRS = {"N": "north", "NE": "northeast", "E": "east", "SE": "southeast", "S": "south", "SW": "southwest", "W": "west", "NW": "northwest"}

def nws_parse(doc):
    """Facts straight from the NWS alert record. Nothing is inferred beyond reformatting."""
    if not isinstance(doc, dict) or not isinstance(doc.get("properties"), dict): return None
    p = doc["properties"]; desc = p.get("description") or ""
    out = {"event": p.get("event") or "", "sender": p.get("senderName") or "", "area": p.get("areaDesc") or "",
           "description": desc,
           "severity": p.get("severity") or "", "certainty": p.get("certainty") or "", "urgency": p.get("urgency") or "",
           "sent": _dt(p.get("sent")), "onset": _dt(p.get("onset")), "ends": _dt(p.get("ends") or p.get("expires")),
           "instruction": _clean(p.get("instruction") or ""), "wea": _p1(p, "CMAMlongtext"),
           "hail": _p1(p, "maxHailSize"), "gust": _p1(p, "maxWindGust"), "tornado": _p1(p, "tornadoDetection"),
           "geometry": doc.get("geometry") if isinstance(doc.get("geometry"), dict) else None}
    for key in ("HAZARD", "SOURCE", "IMPACT"):
        m = re.search(key + r"\.\.\.(.+?)(?:\n\s*\n|$)", desc, re.S)
        out[key.lower()] = _clean(m.group(1)) if m else ""
    for key in ("WHAT", "WHERE", "WHEN", "IMPACTS"):
        m = re.search(r"\*\s*" + key + r"\.\.\.(.+?)(?=\n\s*\*|\n\s*\n|$)", desc, re.S)
        out["b_" + key.lower()] = _clean(m.group(1)) if m else ""
    m = re.search(r"Locations impacted include\.\.\.\s*(.+?)(?:\n\s*\n|$)", desc, re.S)
    out["places"] = _clean(m.group(1)).rstrip(".") if m else ""
    m = re.search(r"At (\d{3,4} [AP]M [A-Z]{3}),\s*(.+?)\s+(?:was )?located\s+(.+?),\s*moving\s+(\w+)\s+at\s+(\d+)\s+mph", _clean(desc))
    if m:
        out.update(obs_time=m.group(1), obs_what=m.group(2), obs_where=m.group(3), move_dir=m.group(4), move_mph=int(m.group(5)))
    else:
        m2 = re.search(r"\.\.\.(\d+)KT\.\.\.", _p1(p, "eventMotionDescription"))
        m3 = re.search(r"\.\.\.(\d+)DEG\.\.\.", _p1(p, "eventMotionDescription"))
        if m2:
            out["move_mph"] = round(int(m2.group(1)) * 1.15078)
            if m3:   # direction the storm is moving TOWARD = from-direction + 180
                deg = (int(m3.group(1)) + 180) % 360
                out["move_dir"] = ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"][int((deg + 22.5) // 45) % 8]
    return out


# ------------------------------------------------------------------ numbers that appear in the story's own words
_NUM = re.compile(r"(?<![\w$.,])(\d{1,3}(?:,\d{3})+|\d+)(?:\s+)((?:[A-Za-z][A-Za-z'\-]+)(?:\s+(?:of|from|in|at|and|were|was)?\s*[A-Za-z][A-Za-z'\-]+){0,3})")
_SKIP_NEXT = re.compile(r"^(?:am|pm|a\.m|p\.m|percent|years?|year-old|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|january|february|march|april|june|july|august|september|october|november|december|counties|county|days?|hours?|minutes?|mph|cst|est|edt|pdt|pst|utc)\b", re.I)

def story_numbers(texts, limit=2):
    out, seen = [], set()
    for t in texts:
        for m in _NUM.finditer(t or ""):
            n, rest = m.group(1), m.group(2)
            if _SKIP_NEXT.match(rest) or int(n.replace(",", "")) in range(1900, 2100) or n in seen: continue
            words = re.split(r"(?<=[,;.])\s|\s", rest.strip())
            noun = " ".join(words[:6]).rstrip(",;.")
            if not noun or not words[0][0].islower(): continue   # "35 bears", not "3 Teens Face"
            seen.add(n); out.append((n, noun, t))
            if len(out) >= limit: return out
    return out


# ------------------------------------------------------------------ related stories
def related(cid, it, pool, lat, lon, k=4):
    cat = str(it.get("k") or "").lower()
    t0 = _dt(it.get("t") or it.get("fs"))
    rows = []
    for x in pool:
        if str(x.get("id")) == cid or str(x.get("k") or "").lower() != cat: continue
        tx = _dt(x.get("t"))
        if not tx or (t0 and abs((tx - t0).total_seconds()) > 36 * 3600): continue
        score = int(x.get("r") or 0) * 10
        if lat is not None and x.get("lat") is not None:
            try:
                import math
                d = math.hypot(float(x["lat"]) - lat, (float(x["lon"]) - lon) * math.cos(math.radians(lat)))
                score += 25 if d < 6 else (8 if d < 15 else 0)
            except Exception:
                pass
        rows.append((score, str(x.get("t") or ""), x))
    rows.sort(key=lambda r: (r[0], r[1]), reverse=True)
    out, heads = [], set()
    for _s, _t, x in rows:
        h = re.sub(r"[^a-z]+", "", str(x.get("h") or "").lower())[:50]
        if h in heads: continue
        heads.add(h); out.append(x)
        if len(out) >= k: break
    return out


# ------------------------------------------------------------------ icons (inline SVG, no emoji)
def ic(name):
    P = {"pin": '<path d="M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
         "map": '<path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2zM9 4v14M15 6v14"/>',
         "x": '<path d="M4 4l16 16M20 4 4 20" />',
         "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
         "share": '<path d="M12 3v12M7 8l5-5 5 5M5 13v6h14v-6"/>',
         "back": '<path d="M15 5l-7 7 7 7"/>',
         "out": '<path d="M7 17 17 7M9 7h8v8"/>'}
    return f'<svg class="s4-i" viewBox="0 0 24 24" aria-hidden="true">{P.get(name, "")}</svg>'

def xlogo():
    return ('<svg class="s4-i" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" stroke="none" d="M17.75 3h3.07l-6.7 7.66L22 21h-6.17l-4.83-6.32L5.47 21H2.4l7.17-8.2L2 3h6.33l4.37 5.77L17.75 3zm-1.08 16.2h1.7L7.4 4.7H5.57l11.1 14.5z"/></svg>')


# ------------------------------------------------------------------ page
def build(cid):
    """Gather everything the page shows. Returns a dict, or None when the story is unknown."""
    import story
    r, al = story._known_row(cid)      # same lookup as the previous page: blackout.db, hub store, writer db, ledger (old and new ids)
    if not r: return None
    try: story._ensure_writeup(cid, r, al)
    except Exception: pass
    al = al or []
    pr = _pool_row(cid)
    note = _note(cid)
    title_raw = r.get("title") or pr.get("h") or ""
    try:
        title = story._display_title(title_raw, r.get("location") or "", sources=[a.get("title") or "" for a in al or []])
    except Exception:
        title = title_raw
    try:
        import wire_translate as WTR
        title = WTR.text_en(title)
    except Exception:
        pass
    rank = int(r.get("rank") or pr.get("r") or 0)
    watch = int(r.get("watchlist") or 0)
    cat = str(r.get("category") or pr.get("k") or "").strip()
    loc = r.get("location") or pr.get("loc") or ""
    place = _place(title, loc)
    lat, lon = r.get("lat"), r.get("lon")
    if lat is None and pr.get("lat") is not None: lat, lon = pr.get("lat"), pr.get("lon")
    prec = "point" if lat is not None else ""
    if lat is None:
        g = _geocode(place or loc)
        if g: lat, lon, prec = g
    links = []
    try: links = json.loads(r["links"]) if isinstance(r.get("links"), str) else (r.get("links") or [])
    except Exception: links = []
    if not links:
        links = [{"url": a.get("source_url"), "source": a.get("source")} for a in al or [] if a.get("source_url")]
    if not links and pr.get("l"):
        links = [{"url": l.get("u"), "source": l.get("s")} for l in pr.get("l") or []]
    nws = nws_parse(nws_fetch(nws_url(links))) if nws_url(links) else None
    summ = (pr.get("d") or pr.get("s") or "").strip()
    brief = r.get("brief") or ""
    try:   # Dec 4 2026 (Matt t527u/t528u): a wire-service press release or promo / advice piece is not a Wire story (official recalls and agency releases pass)
        import press_release as _PRg
        if not nws and _PRg.reason(title_raw, " ".join([summ, brief])[:1500], [str((l or {}).get("source") or "") for l in links], links):
            raise Gone()
    except Gone:
        raise
    except Exception:
        pass
    if (not str(loc or "").strip() or str(loc).strip() == "Not listed") and not nws:
        # Dec 4 2026 (Matt t527u/t528u): the stored place is empty -> read it from the dateline, headline, dek and body
        g_ = _derive_place(cid, title_raw, [brief, summ, (note.get("what_happened") or "") if isinstance(note, dict) else ""], str((links[0] or {}).get("source") or "") if links else "")
        if g_:
            loc = g_["label"]; place = _place(title, loc)
            if lat is None and g_.get("lat") is not None: lat, lon, prec = g_["lat"], g_["lon"], "city"
    try:
        what = story._what(brief, title_raw)
    except Exception:
        what = ""
    try:
        import wire_translate as WTR2
        what = WTR2.text_en(what)
    except Exception:
        pass
    try:   # t482u: never publish a photo caption / alt text as the story H1
        import headline_quality as HQ
        t2, _why = HQ.apply(title, what or brief)
        if t2 is None: raise Gone()
        title = t2
    except Gone:
        raise
    except Exception:
        pass
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()
    dek = (note.get("story", {}) or {}).get("dek") if isinstance(note.get("story"), dict) else ""
    if _is_generic_dek(dek): dek = ""
    # why_it_matters is analysis, not the lead; render() will set the dek from the first story sentence
    if nws and not dek and nws.get("obs_what"):
        dek = f"At {nws['obs_time']}, {nws['obs_what']} was located {nws['obs_where']}, moving {nws.get('move_dir', '')} at {nws['move_mph']} mph."
    if nws and not dek and nws.get("b_what"):
        dek = nws["b_what"]
    if not dek:
        for cand in (summ, what):
            c = _clean(cand)
            if c and norm(c) != norm(title) and norm(title)[:50] not in norm(c) and len(c) > 25 and not c.startswith(("TOR", "SVR", "FFW")):
                dek = c; break
    if nws and not dek and nws.get("obs_what"):
        dek = f"At {nws['obs_time']}, {nws['obs_what']} was located {nws['obs_where']}, moving {nws.get('move_dir', '')} at {nws['move_mph']} mph."
    first = _dt(r.get("event_time") or r.get("first_seen") or pr.get("fs"))
    seen = _dt(r.get("first_seen") or pr.get("fs"))
    upd = _dt(r.get("updated") or pr.get("u") or r.get("first_seen"))
    srcs, sset = [], set()
    for l in links:
        u = str((l or {}).get("url") or "")
        if not u.startswith("http"): continue
        s = str(l.get("source") or "") or re.sub(r"^https?://(www\.)?([^/]+).*$", r"\2", u)
        try:   # Dec 4 2026 (Matt t527u/t528u): a reader sees the outlet, never an internal feed label ("PR Newswire energy (patent filter)")
            import press_release as _PRo
            s = _PRo.clean_outlet(s) or s
        except Exception:
            pass
        host = re.sub(r"^www\.", "", re.sub(r"^https?://", "", u).split("/")[0])
        if u in sset: continue
        sset.add(u); srcs.append({"name": s, "host": host, "url": u})
    fams = [f for f in str(r.get("families") or "").split(",") if f.strip()]
    n_out = max(len({s["name"] for s in srcs}), int(pr.get("f") or 0), len(set(fams)))
    photo = None
    if not (nws and nws.get("geometry")):
        try:
            import story_photo as SP
            if SP.has_photo(cid):
                c = SP.db_choice(cid) or {}
                photo = {"src": f"/preview/story/{cid}/photo.jpg", "credit": c.get("credit") or "", "license": c.get("license") or "",
                         "label": c.get("label") or c.get("caption") or "", "link": c.get("link") or ""}
        except Exception:
            photo = None
    x7img = None
    try:   # t520u: the image x7 posted to X for this story is the hero and the share card (story_image is the one source of truth)
        import story_image as SIM
        x7img = SIM.hero(cid)
    except Exception:
        x7img = None
    xu = ""
    try:   # the previous page's Post on X intent: baked-in ready.tags, hub tag builder (5+ ordered legal tags), x_share body
        xu = story._story_intent(cid, title, r.get("location") or "", r.get("category") or "", brief, rank, watch, r.get("hidden") or 0, al, what) or ""
    except Exception:
        xu = ""
    xu = xu or pr.get("xu") or ""
    tags = []
    try:
        from urllib.parse import urlparse, parse_qs, unquote
        q = parse_qs(urlparse(xu).query)
        tags = [("#" + t.lstrip("#")) for t in re.split(r"[,\s]+", (q.get("hashtags") or [""])[0]) if t.strip("#")]
        if not tags: tags = re.findall(r"#\w+", unquote((q.get("text") or [""])[0]))
    except Exception:
        tags = []
    if not tags: tags = [t if str(t).startswith("#") else "#" + str(t) for t in (pr.get("tg") or []) if isinstance(t, str)]
    since_n = 0
    return dict(cid=cid, r=r, pr=pr, note=note, title=title, rank=rank, watch=watch, cat=cat, place=place, loc=loc, lat=lat, lon=lon, prec=prec,
                nws=nws, dek=dek, what=what, what_raw=_what_full(brief), summ=summ, first=first, seen=seen, upd=upd, srcs=srcs, n_out=n_out, photo=photo, al=al,
                tags=tags[:8], xu=xu, x7img=x7img)


def _tile(label, value, sub=""):
    value = E(value).replace("/", "/\u200b")
    return (f'<div class="s4-w s4-rv"><p class="s4-wl">{E(label)}</p><p class="s4-wv">{value}</p>'
            + (f'<p class="s4-ws">{E(sub)}</p>' if sub else "") + '</div>')

def _stat(value, label, sub="", count=None, hot=False):
    cnt = f' data-count="{E(count)}"' if count is not None else ""
    txt = " s4-sv-t" if re.search(r"[A-Za-z]{3,}", str(value)) else ""
    return (f'<div class="s4-st s4-rv{" s4-hot" if hot else ""}"><p class="s4-sv{txt}"{cnt}>{E(value)}</p><p class="s4-sl">{E(label)}</p>'
            + (f'<p class="s4-ss">{E(sub)}</p>' if sub else "") + '</div>')

def _hd(eb, h2, sub=""):
    return (f'<header class="s4-hd s4-rv"><p class="s4-eb">{E(eb)}</p><h2 class="s4-h2">{E(h2)}</h2>'
            + (f'<p class="s4-hsub">{E(sub)}</p>' if sub else "") + '</header>')

def _sec(cls, inner, wrap="s4-wrap"):
    return f'<section class="s4-sec {cls}"><div class="{wrap}">{inner}</div></section>'


# ------------------------------------------------------------------ chart data (all from the Wire's own pool, read-only)
_TYPE_RE = re.compile(r"^(.{3,60}?\b(?:Warning|Watch|Advisory|Statement|Outlook|Emergency))\b", re.I)
_US = {"USA", "US", "United States"}

_ST = dict(AL="Alabama", AK="Alaska", AZ="Arizona", AR="Arkansas", CA="California", CO="Colorado", CT="Connecticut", DE="Delaware", FL="Florida",
           GA="Georgia", HI="Hawaii", ID="Idaho", IL="Illinois", IN="Indiana", IA="Iowa", KS="Kansas", KY="Kentucky", LA="Louisiana", ME="Maine",
           MD="Maryland", MA="Massachusetts", MI="Michigan", MN="Minnesota", MS="Mississippi", MO="Missouri", MT="Montana", NE="Nebraska",
           NV="Nevada", NH="New Hampshire", NJ="New Jersey", NM="New Mexico", NY="New York", NC="North Carolina", ND="North Dakota", OH="Ohio",
           OK="Oklahoma", OR="Oregon", PA="Pennsylvania", RI="Rhode Island", SC="South Carolina", SD="South Dakota", TN="Tennessee", TX="Texas",
           UT="Utah", VT="Vermont", VA="Virginia", WA="Washington", WV="West Virginia", WI="Wisconsin", WY="Wyoming", DC="Washington, D.C.", PR="Puerto Rico")
_STN = set(_ST.values())

def _group_key(x, weather):
    h = str(x.get("h") or "")
    if weather:
        m = _TYPE_RE.match(h)
        if m: return m.group(1).strip().title().replace("Nws", "NWS")
        return "Weather news"
    parts = [p.strip() for p in str(x.get("loc") or "").split(",") if p.strip()]
    if not parts: return None
    us = parts[-1] in _US
    for p in reversed(parts[:-1] if us else parts):
        if p.upper() in _ST: return _ST[p.upper()]
        if p in _STN: return p
    return "Elsewhere in the US" if us else "Outside the US"

def _pool_edge():
    try:
        import wire_timeline as WT
        return _dt(str(WT._POOL.get("edge_all") or "").partition("|")[0])
    except Exception:
        return None


def chart_data(d, pool, now=None, edge=None):
    now = now or datetime.now(timezone.utc)
    cat = str((d["pr"] or {}).get("k") or d["cat"] or "").lower()
    weather = cat in ("weather", "natural disaster")
    ts = [t for t in (_dt(x.get("t")) for x in pool) if t]
    if not ts: return None
    # Older pool rows past the "all" scan edge are only high-rank extras; counting them would show false lulls.
    edge = _pool_edge() if edge is None else edge
    if edge and edge > min(ts):
        ts = [t for t in ts if t >= edge] or ts
    # the Wire pool only reaches back so far; never draw hours it does not cover as zero
    nh = max(1, min(48, int((now.replace(minute=0, second=0, microsecond=0) - min(ts).replace(minute=0, second=0, microsecond=0)).total_seconds() // 3600) + 1))
    win = min(24, nh)
    hour0 = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=nh - 1)
    same, allday = [], []
    for x in pool:
        t = _dt(x.get("t"))
        if not t or t < hour0 or t > now + timedelta(minutes=5): continue
        if t >= now - timedelta(hours=win): allday.append(x)
        if str(x.get("k") or "").lower() == cat: same.append((t, x))
    if not same: return None
    hours = [{"t": iso(hour0 + timedelta(hours=i)), "n": 0, "top": []} for i in range(nh)]
    for t, x in same:
        i = int((t - hour0).total_seconds() // 3600)
        if 0 <= i < nh:
            hours[i]["n"] += 1; hours[i]["top"].append(x)
    for hh in hours:
        hh["top"] = [{"id": x.get("id"), "h": str(x.get("h") or "")[:120], "r": int(x.get("r") or 0)}
                     for x in sorted(hh["top"], key=lambda z: -(z.get("r") or 0))[:2]]
    mark = -1
    if d["seen"] and d["seen"] >= hour0:
        mark = int((d["seen"] - hour0).total_seconds() // 3600)
    groups = {}
    for t, x in same:
        if t < now - timedelta(hours=win): continue
        g = _group_key(x, weather)
        if g: groups.setdefault(g, []).append(x)
    own = _group_key(d["pr"] or {"h": d["title"], "loc": d["loc"]}, weather) or _group_key({"loc": d["loc"]}, weather)
    fixed = [g for g in groups.items() if g[0] == "Outside the US"]
    gl = sorted([g for g in groups.items() if g not in fixed and g[0] != "Elsewhere in the US"], key=lambda kv: -len(kv[1]))
    top, rest = gl[:5], gl[5:] + [g for g in groups.items() if g[0] == "Elsewhere in the US"]
    if own in dict(rest):   # always show the story's own group
        top = top[:max(0, len(top) - 1)] + [(own, groups[own])]; rest = [g for g in gl if g[0] not in dict(top)]
    slices = [{"label": k, "n": len(v), "own": k == own,
               "top": [{"id": x.get("id"), "h": str(x.get("h") or "")[:120], "r": int(x.get("r") or 0)} for x in sorted(v, key=lambda z: -(z.get("r") or 0))[:3]]}
              for k, v in top]
    if rest:
        slices.append({"label": "Rest of the US" if not weather else "Everything else", "n": sum(len(v) for _k, v in rest), "own": False, "top": []})
    for k, v in fixed:
        slices.append({"label": k, "n": len(v), "own": k == own,
                       "top": [{"id": x.get("id"), "h": str(x.get("h") or "")[:120], "r": int(x.get("r") or 0)} for x in sorted(v, key=lambda z: -(z.get("r") or 0))[:3]]})
    ranks = [0] * 11
    for x in allday:
        r = int(x.get("r") or 0)
        if 0 <= r <= 10: ranks[r] += 1
    return {"cat": CAT_LABEL.get(cat, cat.title() or "Stories"), "weather": weather, "hours": hours, "mark": mark,
            "slices": slices, "by": "type" if weather else "place", "ranks": ranks, "rank": d["rank"], "names": RANK_NAMES,
            "n24": sum(s["n"] for s in slices), "win": win, "nh": nh}


def radar_album(nws, d):
    """Real NEXRAD snapshots of the warned area at key moments (Iowa Environmental Mesonet radmap; NOAA data, public domain)."""
    g = nws.get("geometry") if nws else None
    st, en = (nws or {}).get("onset") or (nws or {}).get("sent"), (nws or {}).get("ends")
    if not g or not st or not en: return []
    xs, ys = [], []
    def walk(c):
        if c and isinstance(c[0], (int, float)): xs.append(c[0]); ys.append(c[1])
        else:
            for k in c: walk(k)
    walk(g.get("coordinates") or [])
    if not xs: return []
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    span = max(max(xs) - min(xs), (max(ys) - min(ys)) * 1.33, 0.5) * 2.4
    bbox = f"{cx - span / 2:.3f},{cy - span / 2.66:.3f},{cx + span / 2:.3f},{cy + span / 2.66:.3f}"
    now = datetime.now(timezone.utc)
    mid = st + (en - st) / 2
    pts = [(st - timedelta(minutes=20), "20 minutes before the warning"), (st, "As the warning was issued"),
           (mid, "Halfway through the warning"), (en, "As the warning ended")]
    out = []
    for t, cap in pts:
        if t > now - timedelta(minutes=10): continue   # never show a frame from the future or one the archive does not have yet
        tu = t.astimezone(timezone.utc); tu = tu - timedelta(minutes=tu.minute % 5, seconds=tu.second, microseconds=tu.microsecond)
        src = ("https://mesonet.agron.iastate.edu/GIS/radmap.php?layers[]=nexrad&layers[]=sbw&layers[]=uscounties&layers[]=interstates"
               f"&ts={tu.strftime('%Y%m%d%H%M')}&bbox={bbox}&width=1200&height=940")
        out.append({"src": src, "cap": cap, "time": et_time(t) + " ET", "alt": f"NEXRAD radar over {d['place'] or 'the warned area'} at {et_time(t)} ET"})
    return out


def nearby(cid, pool, lat, lon, km=350, hours=48, k=6):
    if lat is None: return []
    import math
    now = datetime.now(timezone.utc); out = []
    for x in pool:
        if str(x.get("id")) == cid or x.get("lat") is None: continue
        t = _dt(x.get("t"))
        if not t or (now - t).total_seconds() > hours * 3600: continue
        try:
            dk = math.hypot(float(x["lat"]) - lat, (float(x["lon"]) - lon) * math.cos(math.radians(lat))) * 111.2
        except Exception:
            continue
        if dk <= km: out.append((dk, x))
    out.sort(key=lambda z: (-(int(z[1].get("r") or 0)), z[0]))
    seen, res = set(), []
    for dk, x in out:
        h = re.sub(r"[^a-z]+", "", str(x.get("h") or "").lower())[:50]
        if h in seen: continue
        seen.add(h); res.append((dk, x))
        if len(res) >= k: break
    return res


def next_story(cid, pool, cat):
    now = datetime.now(timezone.utc)
    c = [x for x in pool if str(x.get("id")) != cid and _dt(x.get("t")) and (now - _dt(x.get("t"))).total_seconds() < 12 * 3600]
    c.sort(key=lambda x: (-(int(x.get("r") or 0)), str(x.get("k") or "").lower() != cat, -_dt(x.get("t")).timestamp()))
    return c[0] if c else None


def _card(x, extra="", base="/preview/story/"):
    rx = int(x.get("r") or 0)
    k = str(x.get("k") or "").lower()
    return (f'<a class="s4-rel s4-rv" href="{base}{E(x.get("id"))}"><span class="s4-relr{" s4-hot" if rx >= 7 else ""}">{rx}</span>'
            f'<span class="s4-relb"><span class="s4-relm">{E(CAT_LABEL.get(k, k.title()))}' + (f' · {E(x.get("loc"))}' if x.get("loc") else "")
            + f'</span><span class="s4-relh">{E(x.get("h") or "")}</span><span class="s4-relt"><span data-ago="{E(x.get("t") or "")}"></span>{E(extra)}</span></span></a>')


def render(cid, live=False, since=""):
    d = build(cid)
    if not d: return None
    base = "/wire/" if live else "/preview/story/"
    nws, rank, cat = d["nws"], d["rank"], d["cat"]
    hot = rank >= 7
    catl = CAT_LABEL.get(cat.lower(), cat.title() if cat else "Story")
    pool = _pool_items()
    note = d["note"]
    # Full story text first, so the dek under the headline can be the lead (who, what, when, where).
    prose = _nws_prose(nws, d.get("dek") or "") if nws else _desk_prose(note, d.get("summ") or "", d.get("what") or "", d.get("dek") or "", d.get("what_raw") or "")
    d["dek"] = _lead_dek(prose, d.get("dek") or "", note.get("why_it_matters") or "")
    impacts = _sentences(nws.get("impact") or nws.get("b_impacts")) if nws else []
    # ---------------- hero media
    hero_kind, hero_media, hero_cap, geo_json = "earth", "", "", None
    radar_stamp = ""
    if nws and nws.get("geometry"):
        _t = nws.get("sent") or nws.get("onset") or d["first"]
        if _t:
            _tu = _t.astimezone(timezone.utc); _tu = _tu - timedelta(minutes=_tu.minute % 5, seconds=_tu.second, microseconds=_tu.microsecond)
            radar_stamp = _tu.strftime("%Y%m%d%H%M")
    if d.get("x7img"):
        hx = d["x7img"]; hero_kind = "x7"
        geo_json = nws["geometry"] if (nws and nws.get("geometry")) else None      # the live radar map moves down to "Where" (below)
        hero_media = (f'<img class="s4-himg" src="{E(hx["src"])}" width="{int(hx["w"])}" height="{int(hx["h"])}" alt="{E(hx["alt"] or d["title"])}" '
                      f'fetchpriority="high" decoding="async">')
        hero_cap = hx.get("credit_line") or ""
    elif nws and nws.get("geometry"):
        hero_kind = "radar"; geo_json = nws["geometry"]
        t = nws.get("sent") or nws.get("onset") or d["first"]
        stamp = radar_stamp
        hero_media = (f'<div class="s4-map s4-map-hero" id="s4_hero_map" data-lat="{E(d["lat"] or "")}" data-lon="{E(d["lon"] or "")}" '
                      f'data-radar="{E(stamp)}" data-hot="{1 if hot else 0}" aria-label="Radar at the time of the warning"></div>')
        hero_cap = f'Radar at {et_time(t)} ET · warned area outlined' if t else "Radar · warned area outlined"
    elif d["photo"]:
        hero_kind = "photo"
        hero_media = f'<img class="s4-himg" src="{E(d["photo"]["src"])}" alt="{E(d["photo"]["label"])}" fetchpriority="high" decoding="async">'
        hero_cap = d["photo"]["label"] or ""
    else:
        hero_media = f'<img class="s4-himg s4-earth" src="{EARTH}" alt="" fetchpriority="high" decoding="async">'
    upd_iso = iso(d["upd"] or d["seen"])
    chips = [f'<span class="s4-chip s4-rank{" s4-hot" if hot else ""}">Rank {rank} · {E(RANK_NAMES.get(rank, ""))}</span>',
             f'<span class="s4-chip">{E(catl)}</span>']
    if nws and nws.get("ends"):
        chips.insert(0, f'<span class="s4-chip s4-status" data-ends="{E(iso(nws["ends"]))}" data-start="{E(iso(nws.get("onset") or nws.get("sent")))}">{E(nws["event"] or "Alert")}</span>')
    map_href = map_story_href(cid)
    show_map = has_map_location(d["lat"], d["lon"], d.get("place") or d.get("loc") or "")
    pills = []
    if show_map:
        pills.append(f'<a class="s4-pill" href="{E(map_href)}">{ic("map")}<span>Show on map</span></a>')
    pills.append(f'<a class="s4-pill" href="#s4_more">{ic("share")}<span>Share</span></a>')
    body = [(f'<section class="s4-hero s4-hero-{hero_kind}"><div class="s4-hm">{hero_media}</div><div class="s4-veil"></div>'
             f'<div class="s4-hc"><div class="s4-chips">{"".join(chips)}</div><h1 class="s4-h1">{E(d["title"])}</h1>'
             + (f'<p class="s4-dek">{E(d["dek"])}</p>' if d["dek"] else "")
             + f'<p class="s4-loc"><span class="s4-live" data-ago="{E(upd_iso)}"><i class="s4-dot{" hot" if hot else ""}"></i><span>Updated {E(et_full(d["upd"] or d["seen"]))}</span></span>'
             + (f'<span class="s4-locp">{ic("pin")}<span>{E(d["place"])}</span></span>' if d["place"] else "") + '</p>'
             + f'<div class="s4-pills">{"".join(pills)}</div></div>'
             + (f'<p class="s4-hcap">{E(hero_cap)}</p>' if hero_cap else "")
             + '<a class="s4-scroll" href="#s4_start" aria-label="Scroll to the story"><i></i></a></section>')]
    # Desk brief label and Analysis: the same words the previous page printed (story_report.render), which the newsletter brief gate looks for
    desk_note = bool(note.get("what_happened"))
    brief_lab = ""
    if desk_note:
        upd_ = _dt(d["r"].get("updated"))
        gen_ = _dt(note.get("generated_at"))
        try:
            import story_report as SR_
            when_ = SR_.et(note.get("generated_at"), True)
        except Exception:
            when_ = et_full(gen_)
        brief_lab = (f'<p class="s4-brief-lab">{E(note.get("edition") or "BLACKOUT.NETWORK brief")}, written {E(when_)} from the sources listed below.'
                     + (" The story has had new reports since." if upd_ and gen_ and upd_ > gen_ else "") + '</p>')
    analysis = ""
    if desk_note:
        an_ = [x for x in (note.get("analysis"), note.get("pattern")) if x and str(x).strip()]
        why = (note.get("why_it_matters") or "").strip()
        if why and not _is_generic_dek(why) and _norm_txt(why) not in _norm_txt(" ".join(an_) + " " + " ".join(prose)):
            an_.append(why)
        if an_:
            analysis = ('<div class="s4-analysis s4-rv"><p class="s4-an-k">Analysis</p>'
                        + "".join(f'<p class="s4-an-p">{E(_clean(x))}</p>' for x in an_) + '</div>')
    # The story (full text, uncut) comes immediately after the hero, before essentials / numbers / radar.
    if prose:
        body.append(f'<section class="s4-sec s4-story" id="s4_start"><div class="s4-wrap s4-mid">'
                    + _hd("What happened", "The story") + brief_lab + '<div class="s4-beats">'
                    + "".join(f'<p class="s4-beat s4-rv">{E(p)}</p>' for p in prose) + '</div>' + analysis + '</div></section>')
    elif brief_lab or analysis:
        body.append(f'<section class="s4-sec s4-story" id="s4_start"><div class="s4-wrap s4-mid">'
                    + _hd("What happened", "The story") + brief_lab + analysis + '</div></section>')
    # ---------------- 1. five Ws (swipe on phones)
    tiles = []
    if nws:
        snd = re.sub(r"^NWS\s+", "", nws.get("sender") or "").strip()
        if snd: tiles.append(("Who", f"National Weather Service, {snd}", "Issuing office"))
        wv = nws.get("event") or ""
        if nws.get("hazard"): wv += ": " + nws["hazard"].rstrip(".").lower()
        elif nws.get("b_what"): wv = nws["b_what"]
        if wv: tiles.append(("What", wv, ""))
        ar = nws.get("b_where") or nws.get("area") or d["place"]
        if ar: tiles.append(("Where", ar, ("Including " + nws["places"]) if nws.get("places") else ""))
        st, en = nws.get("onset") or nws.get("sent"), nws.get("ends")
        if st and en: tiles.append(("When", f"{et_time(st)} to {et_time(en)} ET", st.astimezone(ETZ).strftime("%A, %b %-d")))
        elif nws.get("b_when"): tiles.append(("When", nws["b_when"], ""))
        why = nws.get("source") or nws.get("b_impacts")
        if why: tiles.append(("Why", why.rstrip(".") + ".", "Basis for the alert" if nws.get("source") else ""))
    else:
        if note.get("who"): tiles.append(("Who", note["who"], ""))
        wh = note.get("what_happened") or ""
        if wh and _brief_sents(wh): tiles.append(("What", _brief_sents(wh)[0], ""))
        if d["place"]: tiles.append(("Where", d["place"], "Approximate area" if d["prec"] == "state" else ""))
        if d["first"]: tiles.append(("When", et_full(d["first"]), "Earliest report"))
        if note.get("why_it_matters") and _sentences(note["why_it_matters"]): tiles.append(("Why", _sentences(note["why_it_matters"])[0], ""))
        if d["srcs"]:
            names = list(dict.fromkeys(s["name"] for s in d["srcs"]))
            more = d["n_out"] - min(2, len(names))
            tiles.append(("Reported by", " and ".join(names[:2]) if len(names) <= 2 or more <= 0 else f"{', '.join(names[:2])} and {more} more",
                          f"{d['n_out']} outlet{'s' if d['n_out'] != 1 else ''}"))
    start_attr = "" if (prose or brief_lab or analysis) else ' id="s4_start"'
    if len(tiles) >= 3:
        body.append(f'<section class="s4-sec s4-five"{start_attr}><div class="s4-wrap">{_hd("At a glance", "The essentials")}'
                    f'<div class="s4-ws-row">{"".join(_tile(a, b, c) for a, b, c in tiles)}</div></div></section>')
    elif start_attr:
        body.append('<span id="s4_start"></span>')
    # ---------------- 2. numbers
    stats = []
    if nws:
        if nws.get("move_mph"):
            stats.append(_stat(f'{nws["move_mph"]}', "mph storm motion", ("Moving " + nws["move_dir"]) if nws.get("move_dir") else "", count=nws["move_mph"]))
        try: hz = float(nws.get("hail") or 0)
        except Exception: hz = 0
        if hz > 0: stats.append(_stat(f'{hz:.2f}'.rstrip("0").rstrip(".") + '"', "max hail size", (nws.get("hazard") or "").split(" and ")[-1].rstrip(".").capitalize() if "hail" in (nws.get("hazard") or "") else ""))
        if nws.get("gust"): stats.append(_stat(nws["gust"], "max wind gust", ""))
        st, en = nws.get("onset") or nws.get("sent"), nws.get("ends")
        if st and en and en > st:
            mins = int((en - st).total_seconds() // 60)
            stats.append(_stat(f"{mins}", "minutes under warning" if mins < 180 else "minutes in effect", "", count=mins))
        if nws.get("severity"):
            stats.append(_stat(nws["severity"], "NWS severity", " · ".join(x for x in (nws.get("certainty"), nws.get("urgency")) if x), hot=hot))
    else:
        for n, noun, src in story_numbers([d["title"], d["summ"]]):
            v = int(n.replace(",", ""))
            stats.append(_stat(n, noun, "From the headline" if src == d["title"] else "From the report", count=v if v < 100000 else None))
        if d["n_out"]: stats.append(_stat(str(d["n_out"]), "outlets reporting", "Independent newsrooms", count=d["n_out"]))
    if stats:
        body.append(_sec("s4-nums", _hd("By the numbers", "What we know so far") + f'<div class="s4-st-grid">{"".join(stats)}</div>'))
    # ---------------- 3. photo album (only with 2+ real, right-place, right-time images)
    album = radar_album(nws, d) if nws else []
    if len(album) >= 2:
        figs = "".join(f'<figure class="s4-ph s4-rv" data-i="{i}"><button type="button" class="s4-phb" aria-label="Open image {i + 1} of {len(album)}">'
                       f'<img src="{E(a["src"])}" alt="{E(a["alt"])}" loading="lazy" decoding="async"></button>'
                       f'<figcaption><b>{E(a["time"])}</b> {E(a["cap"])}</figcaption></figure>' for i, a in enumerate(album))
        body.append(f'<section class="s4-sec s4-album"><div class="s4-wrap">{_hd("On radar", "The storm, frame by frame", "NOAA NEXRAD radar of the warned area. Swipe, or tap a frame to open it.")}</div>'
                    f'<div class="s4-phrow" id="s4_album">{figs}</div><div class="s4-wrap"><p class="s4-phn"><span id="s4_phc">1</span> / {len(album)}</p></div></section>')
    # ---------------- 4. expected impact (story text already rendered after the hero)
    if impacts:
        body.append(_sec("s4-impact", _hd("Expected impact", "What it could do", "In the National Weather Service's words")
                         + '<ol class="s4-imp">' + "".join(f'<li class="s4-rv"><span>{i + 1:02d}</span><p>{E(x)}</p></li>' for i, x in enumerate(impacts)) + '</ol>', "s4-wrap s4-mid"))
    # ---------------- 5. rank arc (scrub) + map
    cd = chart_data(d, pool)
    rank_n = (cd or {}).get("ranks") or []
    body.append(_sec("s4-gauge", _hd("How serious is it", f"Rank {rank} of 10: {RANK_NAMES.get(rank, '')}",
                                     "Drag along the arc to compare every level on our scale.")
                     + f'<div class="s4-arcwrap s4-rv"><svg class="s4-arc" id="s4_arc" viewBox="0 0 320 190" role="slider" aria-label="Rank scale" aria-valuemin="0" aria-valuemax="10" aria-valuenow="{rank}" tabindex="0" data-rank="{rank}" data-hot="{1 if hot else 0}"></svg>'
                     f'<div class="s4-arcread"><p class="s4-arcl" id="s4_arcl">{E(RANK_NAMES.get(rank, ""))}</p>'
                     f'<p class="s4-arcs" id="s4_arcs"></p></div></div>'
                     '<p class="s4-note">Ranks follow our published scoring rules. A high rank is not the same as a high risk to you. <a href="/scoring">How we score</a></p>', "s4-wrap s4-mid"))
    if hero_kind != "radar" and d["lat"] is not None:
        cap = d["place"] + (" · approximate area" if d["prec"] == "state" else "")
        _rx = (f' data-radar="{E(radar_stamp)}" data-fit="1"' if (hero_kind == "x7" and geo_json and radar_stamp) else "")
        body.append(f'<section class="s4-sec s4-where"><div class="s4-wrap">{_hd("Where", d["place"] or "On the map")}</div>'
                    f'<div class="s4-mapbleed s4-rv"><div class="s4-map" id="s4_map" data-lat="{E(d["lat"])}" data-lon="{E(d["lon"])}" data-prec="{E(d["prec"])}" data-hot="{1 if hot else 0}"{_rx}></div>'
                    f'<div class="s4-mapbar"><span>{ic("pin")}{E(cap)}</span><a class="s4-pill" href="{E(map_href)}">{ic("map")}<span>Show on map</span></a></div></div></section>')
    todo = (nws or {}).get("instruction") or note.get("what_to_do") or ""
    wea = (nws or {}).get("wea") or ""
    if todo or wea:
        body.append(_sec("s4-todo", _hd("Safety", "What to do") + '<div class="s4-todo-b s4-rv' + (' s4-hot' if hot else '') + '">'
                         + "".join(f'<p class="s4-todo-t">{E(x)}</p>' for x in _sentences(todo))
                         + (f'<p class="s4-wl">Wireless Emergency Alert text</p><blockquote class="s4-wea">{E(wea)}</blockquote>' if wea else "") + '</div>', "s4-wrap s4-mid"))
    # ---------------- 6. activity bars (scrub + range slider) and breakdown donut (tap slices)
    if cd and sum(h["n"] for h in cd["hours"]) >= 3 and cd["nh"] >= 3:
        body.append(_sec("s4-act", _hd("Activity", f"{cd['cat']} on the Wire, hour by hour",
                                       "Drag across the bars to read any hour." + (" The slider sets how far back to look." if cd["nh"] >= 6 else ""))
                         + '<div class="s4-barread s4-rv" id="s4_barread"><p class="s4-barn" id="s4_barn"></p><p class="s4-bart" id="s4_bart"></p><a class="s4-barh" id="s4_barh" href="#"></a></div>'
                         '<div class="s4-bars s4-rv" id="s4_bars"></div>'
                         + (f'<div class="s4-range s4-rv"><span>3 h</span><input type="range" id="s4_span" min="3" max="{cd["nh"]}" step="1" value="{cd["nh"]}" aria-label="Hours shown"><span>{cd["nh"]} h</span><output id="s4_spanv">Last {cd["nh"]} hours</output></div>' if cd["nh"] >= 6 else "")))
    if cd and len(cd["slices"]) >= 2:
        by = "by alert type" if cd["by"] == "type" else "by place"
        body.append(_sec("s4-donut", _hd("Breakdown", f"The last {cd['win']} hours of {cd['cat'].lower()} stories, {by}",
                                         "Tap a slice to pull it out and see its top stories.")
                         + '<div class="s4-dwrap s4-rv"><svg class="s4-dsvg" id="s4_donut" viewBox="0 0 300 300" role="img" aria-label="Breakdown chart"></svg>'
                         '<div class="s4-dside"><ul class="s4-dleg" id="s4_dleg"></ul><div class="s4-dtop" id="s4_dtop"></div></div></div>'))
    if moments := _moments(d, nws, rank):
        lis = "".join(f'<li class="s4-rv"><time>{E(et_time(t))}<small>ET</small></time><div><p class="s4-tlh">{E(h)}</p>'
                      + (f'<p class="s4-tls">{E(s)}</p>' if s else "") + '</div></li>' for t, h, s in moments)
        body.append(_sec("s4-tl", _hd("Timeline", "How it unfolded")
                         + f'<ol class="s4-tlist">{lis}<li class="s4-now s4-rv"><time>Now</time><div><p class="s4-tlh" data-nowline>Tracking</p></div></li></ol>', "s4-wrap s4-mid"))
    since_note = ""
    if live and re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?Z$", since or ""):
        n_new = len({(a.get("source_url") or a.get("title")) for a in d["al"] if (a.get("first_seen") or "") > since})
        since_note = f"{n_new} new report{'s' if n_new != 1 else ''} since {et_full(_dt(since))} ET"
    if d["srcs"]:
        rows = "".join(f'<li class="s4-rv"><a href="{E(s["url"])}" target="_blank" rel="noopener nofollow"><span class="s4-srcn">{E(s["name"])}</span>'
                       f'<span class="s4-srch">{E(s["host"])}</span>{ic("out")}</a></li>' for s in d["srcs"][:8])
        body.append(_sec("s4-srcs", _hd("Coverage", "Who is reporting it", since_note) + f'<ul class="s4-srclist">{rows}</ul>', "s4-wrap s4-mid"))
    # ---------------- 7. keep going
    nx = next_story(cid, pool, str((d["pr"] or {}).get("k") or cat).lower())
    near = nearby(cid, pool, d["lat"], d["lon"])
    rel = related(cid, d["pr"] or {"k": cat, "t": iso(d["seen"])}, pool, d["lat"], d["lon"])
    near_ids = {str(x.get("id")) for _dk, x in near}
    rel = [x for x in rel if str(x.get("id")) not in near_ids][:4]
    more = ['<section class="s4-sec s4-more" id="s4_more"><div class="s4-wrap">' + _hd("Keep going", "What to read next")]
    if nx:
        more.append(f'<a class="s4-next s4-rv" href="{base}{E(nx.get("id"))}"><span class="s4-nextl">Next story</span>'
                    f'<span class="s4-nexth">{E(nx.get("h") or "")}</span><span class="s4-nextm">Rank {int(nx.get("r") or 0)} · '
                    f'{E(CAT_LABEL.get(str(nx.get("k") or "").lower(), str(nx.get("k") or "").title()))}'
                    + (f' · {E(nx.get("loc"))}' if nx.get("loc") else "") + f'</span><span class="s4-nexta">{ic("out")}</span></a>')
    acts = []
    if show_map: acts.append(f'<a class="s4-pill" href="{E(map_href)}">{ic("map")}<span>Show on map</span></a>')
    if near: acts.append(f'<a class="s4-pill" href="#s4_near">{ic("pin")}<span>See what else is happening in this area</span></a>')
    acts.append(f'<a class="s4-pill" href="/wire">{ic("back")}<span>All stories on the Wire</span></a>')
    acts.append(f'<a class="s4-pill" href="https://x.com/BlkoutNtw" target="_blank" rel="noopener">{xlogo()}<span>Follow @BlkoutNtw</span></a>')
    more.append(f'<div class="s4-pills s4-acts s4-rv">{"".join(acts)}</div>')
    if near:
        more.append('<div class="s4-subsec" id="s4_near"><h3 class="s4-h3 s4-rv">Also in this area</h3><div class="s4-relrow">'
                    + "".join(_card(x, f" · {int(round(dk / 1.609))} mi away", base) for dk, x in near[:4]) + '</div></div>')
    if rel:
        more.append(f'<div class="s4-subsec"><h3 class="s4-h3 s4-rv">More {E(catl.lower())} stories</h3><div class="s4-relrow">'
                    + "".join(_card(x, "", base) for x in rel) + '</div></div>')
    tags = "".join(f'<span class="s4-tag">{E(t)}</span>' for t in d["tags"])
    xu = d["xu"] or ("https://x.com/intent/post?" + __import__("urllib.parse").parse.urlencode({"text": d["title"], "url": f"https://blackout.network/wire/{cid}?s=x"}))
    more.append('<div class="s4-subsec s4-center"><h3 class="s4-h3 s4-rv">Share this story</h3>'
                + (f'<div class="s4-tags s4-rv">{tags}</div>' if tags else "")
                + '<div class="s4-pills s4-pills-c s4-rv">'
                + (f'<a class="s4-pill" href="{E(map_href)}">{ic("map")}<span>Show on map</span></a>' if show_map else "")
                + f'<a class="s4-pill s4-pill-solid" href="{E(xu)}" target="_blank" rel="noopener">{xlogo()}<span>Post on X</span></a>'
                f'<button type="button" class="s4-pill" data-copy="https://blackout.network/wire/{E(cid)}">{ic("link")}<span>Copy link</span></button>'
                f'<button type="button" class="s4-pill" data-share hidden>{ic("share")}<span>Share</span></button></div></div></div></section>')
    body.append("".join(more))
    cred = []
    if hero_kind == "radar" or album or (hero_kind == "x7" and geo_json): cred.append("Radar: NOAA NEXRAD via Iowa Environmental Mesonet")
    if hero_kind == "x7" and hero_cap: cred.append(hero_cap.rstrip("."))
    if nws: cred.append("Alert text: National Weather Service")
    if hero_kind == "photo" and d["photo"].get("credit"): cred.append("Photo: " + d["photo"]["credit"] + (f' ({d["photo"]["license"]})' if d["photo"].get("license") else ""))
    if hero_kind == "earth": cred.append("Image: NASA, Earth from orbit (not this event)")
    if d["lat"] is not None: cred.append("Map: OpenFreeMap, OpenStreetMap contributors")
    if d["srcs"] and not nws: cred.append("Reporting: " + ", ".join(dict.fromkeys(s["name"] for s in d["srcs"][:6])))
    body.append('<section class="s4-foot"><div class="s4-wrap s4-mid s4-center">'
                f'<p class="s4-cred">{E(" · ".join(cred))}. <a href="/credits">Image credits</a></p>'
                + ('' if live else f'<p class="s4-prev"><span class="s4-pill s4-pill-xs">Preview layout</span><a class="s4-pill s4-pill-xs" href="/wire/{E(cid)}?layout=classic">Current page</a></p>') +
                '</div></section>')
    data = {"chart": cd, "geo": geo_json}
    dj = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    lightbox = ('<div class="s4-lb" id="s4_lb" hidden role="dialog" aria-modal="true" aria-label="Images"><div class="s4-lbrow" id="s4_lbrow"></div>'
                '<button type="button" class="s4-pill s4-lbx" id="s4_lbx">Close</button><p class="s4-lbc" id="s4_lbc"></p></div>') if len(album) >= 2 else ""
    page_body = (f'<article class="s4" data-cid="{E(cid)}" data-base="{base}">' + "".join(body) + '</article>' + lightbox
                 + f'<script type="application/json" id="s4_data">{dj}</script><style>{CSS}</style><script>{JS}</script>')
    import wire_v2 as W
    if live:
        import story as ST
        tname = ST.tier(rank)[1]
        eff = int(d["r"].get("eff_families") or 0) or len([f for f in str(d["r"].get("families") or "").split(",") if f])
        conf = ("Watchlist, unconfirmed (single source or social only)" if d["watch"] == 1 else ("Background" if d["watch"] == 2 else
                f"Confirmed by {eff} independent source{'' if eff == 1 else 's'}"))
        lead_ = d.get("dek") or _clean(d["what"] or d["title"])
        try:   # Dec 4 2026 (Matt t527u/t528u): the share description is the lead, a whole sentence, no dateline
            import press_release as _PRd
            lead_ = _PRd.complete(lead_, 170) or lead_
        except Exception:
            pass
        lead_ = lead_.rstrip()
        if lead_ and lead_[-1] not in ".!?": lead_ += "."
        desc = (f"{lead_} Rank {rank}/10 ({tname}). {conf}. Every report linked to its source on BLACKOUT.NETWORK.")[:300]
        noindex = (d["watch"] != 0 or rank < 3) and not bool(d["r"].get("desk_story"))
        loc_ = d["place"] or ""
        ld = {"@type": "NewsArticle", "headline": d["title"], "description": desc, "datePublished": d["r"].get("first_seen"),
              "dateModified": d["r"].get("updated"), "url": f"https://blackout.network/wire/{cid}",
              "publisher": {"@type": "NewsMediaOrganization", "@id": "https://blackout.network/#org", "name": "BLACKOUT.NETWORK", "url": "https://blackout.network",
                            "logo": {"@type": "ImageObject", "url": "https://blackout.network/icons/icon-512.png", "width": 512, "height": 512}},
              "author": {"@type": "Organization", "name": "BLACKOUT.NETWORK", "url": "https://blackout.network"},
              "mainEntityOfPage": f"https://blackout.network/wire/{cid}", "image": [ST._topic_og_url(cid, d["r"].get("category"), d["title"])],
              "articleSection": (d["r"].get("category") or "News").title(),
              "isBasedOn": [x["url"] for x in d["srcs"][:10]]}
        if loc_ and loc_ not in ("Not listed", "Global"):
            ld["contentLocation"] = {"@type": "Place", "name": loc_, **({"geo": {"@type": "GeoCoordinates", "latitude": d["r"]["lat"], "longitude": d["r"]["lon"]}}
                                     if d["r"].get("lat") is not None and d["r"].get("lon") is not None else {})}
        ldj = {"@context": "https://schema.org", "@graph": [ld, {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "The Wire", "item": "https://blackout.network/wire"},
            {"@type": "ListItem", "position": 2, "name": d["title"], "item": f"https://blackout.network/wire/{cid}"}]}]}
        page_body += '<script type="application/ld+json">' + json.dumps(ldj, separators=(",", ":")).replace("</", "<\\/") + '</script>'
        out = W.shell(f"{d['title']} | BLACKOUT.NETWORK", desc, page_body, f"/wire/{cid}", rank=rank, noindex=noindex, category=d["r"].get("category"))
    else:
        out = W.shell(f"{d['title']} | BLACKOUT.NETWORK", d["dek"] or d["title"], page_body, f"/preview/story/{cid}", rank=rank, noindex=True)
    out = out.replace('<body class="w2">', '<body class="w2 s4b">', 1)
    out = out.replace("</head>", '<link rel="preconnect" href="https://tiles.openfreemap.org" crossorigin>'
                      + ('<link rel="preconnect" href="https://mesonet.agron.iastate.edu" crossorigin>' if (hero_kind == "radar" or album or (hero_kind == "x7" and geo_json)) else "")
                      + (f'<link rel="preload" as="image" href="{E(d["x7img"]["src"])}">' if hero_kind == "x7" else "")
                      + ('<link rel="preload" as="image" href="' + EARTH + '">' if hero_kind == "earth" else "")
                      + ('<link rel="preload" as="script" href="/api/signal/maplibre-gl.js"><link rel="stylesheet" href="/api/signal/maplibre-gl.css">' if (hero_kind == "radar" or d["lat"] is not None) else "")
                      + "</head>", 1)
    return out


def _moments(d, nws, rank):
    m = []
    if nws:
        if nws.get("sent"): m.append((nws["sent"], f"{nws.get('event') or 'Alert'} issued", nws.get("sender") or ""))
        if nws.get("ends"): m.append((nws["ends"], f"{nws.get('event') or 'Alert'} set to end", "Unless extended or cancelled by the NWS"))
    elif d["first"]:
        m.append((d["first"], "Earliest report", d["srcs"][0]["name"] if d["srcs"] else ""))
    if d["seen"] and not (not nws and any(abs((t - d["seen"]).total_seconds()) < 300 for t, _h, _s in m)):
        m.append((d["seen"], "Logged on BLACKOUT.NETWORK", f"Ranked {rank}/10, {RANK_NAMES.get(rank, '').lower()}"))
    if d["upd"] and d["seen"] and (d["upd"] - d["seen"]).total_seconds() > 300:
        m.append((d["upd"], "Latest update", f"{d['n_out']} outlet{'s' if d['n_out'] != 1 else ''} in the record"))
    m.sort(key=lambda x: x[0])
    return m



_LC = {}          # (cid, since) -> (built_at, html): 90 s page cache for /wire/<id>
_LC_TTL = 90.0


def live(cid, qs=None, headers=None):
    """(code, body, ctype[, headers]) for /wire/<id>, or None to let the previous page render (kill switch, ?layout=classic, unknown id, any error)."""
    if not live_on(): return None
    qs = qs or {}
    if (qs.get("layout") or [""])[0] == "classic": return None
    since = (qs.get("since") or [""])[0][:25]
    key = (cid, since)
    hit = _LC.get(key)
    if hit and time.time() - hit[0] < _LC_TTL: return 200, hit[1], "text/html"
    try:
        out = render(cid, live=True, since=since)
    except Gone:
        gone = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="robots" content="noindex">'
                "<title>Story unavailable | BLACKOUT.NETWORK</title></head><body><p>This story is no longer listed.</p></body></html>")
        return 410, gone, "text/html"
    except Exception:
        import traceback; traceback.print_exc()
        return None
    if not out: return None
    if len(_LC) > 300: _LC.clear()
    _LC[key] = (time.time(), out)
    return 200, out, "text/html"


def handle_get(path, qs=None):
    m = ID_RE.match(path or "")
    if not m or not (on() or (live_on() and m.group(2))): return 404, {"error": "not found"}
    cid = m.group(1)
    if m.group(2):
        try:
            import story_photo as SP
            c = SP.db_choice(cid) or {}
            p = SP.cached(c.get("src") or "") if SP.has_photo(cid) else None
            if p: return 200, open(p, "rb").read(), "image/jpeg", {"Cache-Control": "public, max-age=3600", "X-Robots-Tag": "noindex"}
        except Exception:
            pass
        return 404, {"error": "not found"}
    try:
        out = render(cid)
    except Exception:
        import traceback; traceback.print_exc()
        out = None
    if not out: return 404, {"error": "not found"}
    return 200, out, "text/html", dict(ROBOTS)


CSS = r"""
@font-face{font-family:"S4M";src:url(/fonts/montserrat-latin-wght-normal.woff2) format("woff2");font-weight:100 900;font-display:swap}
@font-face{font-family:"S4I";src:url(/fonts/inter-latin-wght-normal.woff2) format("woff2");font-weight:100 900;font-display:swap}
body.s4b{background:#05060a}
.s4{--bg:#05060a;--fg:#eceef5;--mu:#9aa0a8;--mu2:#6b717b;--ln:rgba(255,255,255,.09);--ln2:rgba(255,255,255,.16);--card:rgba(255,255,255,.03);--red:#e5484d;
  --gut:clamp(22px,5vw,64px);color:var(--fg);font:400 16px/1.6 "S4I",Inter,system-ui,-apple-system,sans-serif;-webkit-font-smoothing:antialiased;overflow-x:clip}
.s4 *{box-sizing:border-box}
.s4 a{color:inherit}
.s4-i{width:16px;height:16px;flex:none;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
.s4-wrap{max-width:1180px;margin:0 auto;padding:0 var(--gut)}
.s4-mid>:not(.s4-hd){max-width:860px}
.s4-center{text-align:center}
/* section rhythm: big quiet gaps, LARGE display headings */
.s4-sec{padding:clamp(96px,13vw,176px) 0 0}
.s4-hd{margin:0 0 clamp(36px,5vw,60px);max-width:900px}
.s4-eb{font:600 11px/1.2 "S4M",Montserrat,system-ui,sans-serif;letter-spacing:.26em;text-transform:uppercase;color:var(--mu);margin:0 0 18px;display:flex;align-items:center;gap:12px}
.s4-eb::before{content:"";width:28px;height:1px;background:currentColor;opacity:.6}
.s4-center .s4-eb{justify-content:center}
.s4-h2{font:700 clamp(34px,6.2vw,76px)/1.02 "S4M",Montserrat,system-ui,sans-serif;letter-spacing:-.035em;margin:0;text-wrap:balance}
.s4-hsub{font-size:clamp(15px,1.4vw,17px);color:var(--mu);margin:20px 0 0;max-width:36em;line-height:1.55}
.s4-h3{font:700 clamp(22px,2.6vw,32px)/1.15 "S4M",Montserrat,sans-serif;letter-spacing:-.02em;margin:0 0 34px}
.s4-subsec{margin-top:clamp(72px,9vw,120px)}
.s4-note{font-size:13px;color:var(--mu2);margin:28px 0 0}.s4-note a{color:var(--mu)}
/* hero */
.s4-hero{position:relative;min-height:min(92svh,940px);display:flex;align-items:flex-end;isolation:isolate}
.s4-hm{position:absolute;inset:0;z-index:-2;overflow:hidden;background:radial-gradient(120% 80% at 70% 20%,#121826 0%,#05060a 70%)}
.s4-himg{width:100%;height:100%;object-fit:cover;display:block;transform:scale(1.06);animation:s4drift 24s ease-out forwards}
/* t520u: the x7 image is the hero at its own 16:9 shape (never cropped by the viewport: its tag and place label sit in the middle 80%), credit under it */
.s4-hero.s4-hero-x7{display:flex;flex-direction:column;align-items:stretch;min-height:0;padding:clamp(76px,9vw,110px) var(--gut) 0;isolation:auto}
.s4-hero-x7 .s4-hm{order:0;width:100%;position:relative;inset:auto;z-index:0;max-width:1180px;margin:0 auto;aspect-ratio:16/9;border-radius:clamp(14px,2vw,26px);background:#05060a;box-shadow:0 30px 80px rgba(0,0,0,.45)}
.s4-hero-x7 .s4-himg{transform:none;animation:none;object-fit:contain;width:100%;height:100%}
.s4-hero-x7 .s4-veil,.s4-hero-x7 .s4-scroll{display:none}
.s4-hero-x7 .s4-hc{order:2;padding:clamp(22px,3vw,40px) 0 clamp(40px,5vw,72px)}
.s4-hero-x7 .s4-hcap{order:1;position:static;width:100%;max-width:1180px;margin:12px auto 0;text-align:left;text-transform:none;letter-spacing:.02em;font-size:11px;line-height:1.5;color:var(--mu2,rgba(236,238,245,.55))}
.s4-earth{object-position:50% 100%;transform-origin:50% 100%;filter:saturate(.9) brightness(.92)}
@keyframes s4drift{to{transform:scale(1)}}
.s4-map{width:100%;height:100%}
.s4-map-hero{position:absolute;inset:0}
.s4-veil{position:absolute;inset:0;z-index:-1;pointer-events:none;background:linear-gradient(0deg,#05060a 0%,rgba(5,6,10,.92) 22%,rgba(5,6,10,.45) 52%,rgba(5,6,10,.05) 72%,rgba(5,6,10,.55) 100%)}
.s4-hero-radar .s4-veil{background:linear-gradient(0deg,#05060a 0%,rgba(5,6,10,.9) 26%,rgba(5,6,10,.25) 55%,rgba(5,6,10,0) 75%,rgba(5,6,10,.6) 100%)}
.s4-hc{width:100%;max-width:1180px;margin:0 auto;padding:120px var(--gut) clamp(64px,8vw,104px)}
.w2-mbtn,#w2_open.w2-mbtn{border-radius:9999px}
.s4-chips{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 20px}
.s4-chip{display:inline-flex;align-items:center;gap:8px;height:30px;padding:0 13px;border-radius:9999px;border:1px solid var(--ln2);background:rgba(5,6,10,.45);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);
  font:600 11px/1 "S4M",Montserrat,sans-serif;letter-spacing:.12em;text-transform:uppercase;color:#d7dae2;white-space:nowrap}
.s4-chip.s4-hot{border-color:rgba(229,72,77,.65);color:#fff;background:rgba(229,72,77,.16)}
.s4-dot{width:7px;height:7px;border-radius:50%;background:#fff;position:relative;flex:none}
.s4-dot::after{content:"";position:absolute;inset:-5px;border-radius:50%;border:1px solid #fff;opacity:0;animation:s4pulse 2.2s ease-out infinite}
.s4-status.s4-on .s4-dot{background:var(--red)}
@keyframes s4pulse{0%{transform:scale(.4);opacity:.9}100%{transform:scale(1.6);opacity:0}}
.s4-status.s4-on{border-color:rgba(229,72,77,.65);background:rgba(229,72,77,.16);color:#fff}
.s4-h1{font:700 clamp(32px,5.8vw,68px)/1.03 "S4M",Montserrat,system-ui,sans-serif;letter-spacing:-.03em;margin:0 0 18px;max-width:17em;text-wrap:balance}
.s4-dek{font-size:clamp(18px,2vw,24px);line-height:1.5;color:#eceef5;max-width:38em;margin:6px 0 20px;text-wrap:pretty}
.s4-loc{display:flex;flex-wrap:wrap;align-items:center;gap:8px 18px;color:var(--mu);font-size:14px;margin:0 0 26px}.s4-live,.s4-locp{display:inline-flex;align-items:center;gap:8px}.s4-live{color:#d7dae2}.s4-dot.hot{background:var(--red)}.s4-dot.hot::after{border-color:var(--red)}
.s4-scroll{position:absolute;left:50%;bottom:18px;width:26px;height:42px;margin-left:-13px;border-radius:9999px;border:1px solid var(--ln2);display:block}
.s4-scroll i{position:absolute;left:50%;top:9px;width:2px;height:8px;margin-left:-1px;border-radius:9999px;background:#fff;animation:s4sc 2s ease-in-out infinite}
@keyframes s4sc{0%{transform:translateY(0);opacity:1}70%{transform:translateY(12px);opacity:0}100%{opacity:0}}
/* pills */
.s4-pills{display:flex;flex-wrap:wrap;gap:10px}
.s4-pills-c{justify-content:center}
.s4-pill{appearance:none;-webkit-appearance:none;text-decoration:none;cursor:pointer;backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);text-align:center}
/* look, size, casing and hover/press/focus come from the shared button system in wire2.css (BN-BUTTON-SYSTEM v3): secondary = .s4-pill, primary = .s4-pill-solid */
.s4-pill-xs{min-height:26px;padding:0 12px;font-size:10px;letter-spacing:.14em;text-transform:uppercase;color:var(--mu);cursor:default;backdrop-filter:none}
.s4-pill[hidden]{display:none}
.s4-hcap{position:absolute;right:var(--gut);top:96px;margin:0;font:500 10px/1.3 "S4M",Montserrat,sans-serif;letter-spacing:.14em;text-transform:uppercase;color:rgba(236,238,245,.7);
  padding:7px 12px;border-radius:9999px;background:rgba(5,6,10,.5);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);max-width:60vw;text-align:right}
/* 5W: no boxes, hairline rules */
.s4-five{padding-top:clamp(72px,9vw,120px)}
.s4-ws-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:40px 24px}
.s4-w{border-top:1px solid var(--ln2);padding:22px 0 0;overflow-wrap:anywhere}
.s4-wl{font:700 11px/1 "S4M",Montserrat,sans-serif;letter-spacing:.24em;text-transform:uppercase;color:var(--mu2);margin:0 0 16px}
.s4-wv{font:600 18px/1.4 "S4M",Montserrat,sans-serif;color:var(--fg);margin:0;letter-spacing:-.005em}
.s4-ws{font-size:13px;color:var(--mu);margin:10px 0 0;line-height:1.45}
/* numbers: no boxes */
.s4-st-grid{display:grid;gap:48px 40px;grid-template-columns:repeat(auto-fit,minmax(180px,1fr))}
.s4-st{position:relative;border-top:1px solid var(--ln2);padding:26px 0 0}
.s4-st.s4-hot{border-top-color:var(--red)}
.s4-sv{font:700 clamp(52px,6.4vw,88px)/.95 "S4M",Montserrat,sans-serif;letter-spacing:-.05em;margin:0 0 14px;font-variant-numeric:tabular-nums}
.s4-sv.s4-sv-t{font-size:clamp(32px,3.4vw,44px);letter-spacing:-.025em;padding-top:.3em}
.s4-sl{font:600 14px/1.35 "S4M",Montserrat,sans-serif;color:#d7dae2;margin:0}
.s4-ss{font-size:13px;color:var(--mu);margin:6px 0 0}
/* album */
.s4-phrow{display:flex;gap:16px;overflow-x:auto;scroll-snap-type:x mandatory;padding:0 max(var(--gut),calc((100vw - 1180px)/2 + var(--gut))) 8px;scrollbar-width:none;-webkit-overflow-scrolling:touch;overscroll-behavior-x:contain}
.s4-phrow::-webkit-scrollbar{display:none}
.s4-ph{flex:0 0 min(78vw,760px);margin:0;scroll-snap-align:center}
.s4-phb{appearance:none;border:0;padding:0;margin:0;display:block;width:100%;aspect-ratio:4/3;overflow:hidden;border-radius:20px;background:#0b0e16;cursor:zoom-in;position:relative}
.s4-phb img{position:absolute;left:0;top:-5%;width:100%;height:auto;display:block;transition:transform .6s cubic-bezier(.2,.8,.2,1)}
.s4-phb:hover img{transform:scale(1.02)}
.s4-ph figcaption{font-size:14px;color:var(--mu);margin:14px 2px 0}.s4-ph figcaption b{color:var(--fg);font-weight:600;margin-right:6px}
.s4-phn{font:600 12px/1 "S4M",Montserrat,sans-serif;letter-spacing:.2em;color:var(--mu2);margin:22px 0 0}
.s4-lb{position:fixed;inset:0;z-index:3000;background:rgba(3,4,7,.97);display:flex;flex-direction:column;justify-content:center}
.s4-lb[hidden]{display:none}
.s4-lbrow{display:flex;overflow-x:auto;scroll-snap-type:x mandatory;scrollbar-width:none;width:100%}
.s4-lbrow::-webkit-scrollbar{display:none}
.s4-lbrow figure{flex:0 0 100%;scroll-snap-align:center;margin:0;padding:0 16px;display:flex;flex-direction:column;align-items:center}
.s4-lbrow .s4-lbi{width:min(100%,calc(80vh*4/3));aspect-ratio:4/3;overflow:hidden;position:relative;border-radius:12px}
.s4-lbrow img{position:absolute;left:0;top:-5%;width:100%;height:auto}
.s4-lbrow figcaption{color:#c4c8d0;font-size:14px;margin:14px 0 0;text-align:center}
.s4-lbx{position:absolute;top:18px;right:18px;min-height:40px}
.s4-lbc{position:absolute;top:28px;left:22px;margin:0;font:600 12px/1 "S4M",Montserrat,sans-serif;letter-spacing:.2em;color:var(--mu)}
/* story beats: short scannable blocks */
.s4 p.s4-brief-lab{font-size:13px;line-height:1.5;color:var(--mu);margin:0;padding:0 0 clamp(28px,4vw,44px);max-width:34em}
.s4-analysis{margin-top:clamp(28px,4vw,44px);max-width:34em;padding-left:clamp(18px,3vw,32px);border-left:1px solid var(--ln)}
.s4 p.s4-an-k{font:600 12px/1 "S4M",Inter,sans-serif;letter-spacing:.14em;text-transform:uppercase;color:var(--mu);margin:0;padding:0 0 14px}
.s4 p.s4-an-p{font-size:clamp(16px,1.6vw,19px);line-height:1.6;color:#c4c8d0;margin:0;padding:0 0 14px}
.s4-beats{display:flex;flex-direction:column;gap:clamp(28px,4vw,44px)}
.s4-beat{font-size:clamp(19px,2vw,24px);line-height:1.55;color:#dfe2e8;margin:0;max-width:34em;padding-left:clamp(18px,3vw,32px);border-left:1px solid var(--ln2)}
.s4-beat:first-child{color:#fff;font-size:clamp(22px,2.6vw,30px);line-height:1.45;border-left-color:#fff}
.s4-imp{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:34px}
.s4-imp li{display:grid;grid-template-columns:64px 1fr;gap:16px;align-items:baseline}
.s4-imp span{font:700 30px/1 "S4M",Montserrat,sans-serif;color:var(--mu2);letter-spacing:-.03em}
.s4-imp p{margin:0;font-size:clamp(18px,1.9vw,22px);line-height:1.5;color:#dfe2e8}
/* rank arc */
.s4-arcwrap{display:grid;grid-template-columns:minmax(0,560px) 1fr;gap:clamp(24px,5vw,64px);align-items:center}
.s4-arc{width:100%;height:auto;touch-action:none;cursor:grab;display:block;overflow:visible;outline:none;-webkit-user-select:none;user-select:none}
.s4-arc:active{cursor:grabbing}
.s4-arcn-x{font:700 clamp(84px,11vw,140px)/.9 "S4M",Montserrat,sans-serif;letter-spacing:-.06em;margin:0;font-variant-numeric:tabular-nums}
.s4-arcn.hot{color:var(--red)}
.s4-arcl{font:600 clamp(20px,2.2vw,28px)/1.2 "S4M",Montserrat,sans-serif;margin:10px 0 10px}
.s4-arcs{color:var(--mu);margin:0;font-size:15px;min-height:3em}
/* activity bars */
.s4-barread{min-height:132px;margin:0 0 18px}
.s4-barn{font:700 clamp(48px,6vw,72px)/1 "S4M",Montserrat,sans-serif;letter-spacing:-.04em;margin:0;font-variant-numeric:tabular-nums}
.s4-bart{font:600 14px/1.4 "S4M",Montserrat,sans-serif;color:#d7dae2;margin:8px 0 6px}
.s4-barh{display:block;color:var(--mu)!important;font-size:14px;text-decoration:none;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%;min-height:1.6em}
.s4-barh:hover{color:var(--fg)!important}
.s4-bars{height:clamp(180px,24vw,260px);touch-action:pan-y;cursor:crosshair;-webkit-user-select:none;user-select:none}
.s4-bars svg{width:100%;height:100%;display:block;overflow:visible}
.s4-range{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin-top:34px;color:var(--mu2);font:600 11px/1 "S4M",Montserrat,sans-serif;letter-spacing:.12em}
.s4-range output{flex-basis:100%;order:-1;color:#d7dae2;font-size:12px;letter-spacing:.18em;text-transform:uppercase;margin-bottom:6px}
.s4-range input{-webkit-appearance:none;appearance:none;flex:1;min-width:160px;max-width:520px;height:30px;background:transparent;margin:0;cursor:pointer}
.s4-range input::-webkit-slider-runnable-track{height:4px;border-radius:9999px;background:linear-gradient(90deg,#fff var(--p,40%),rgba(255,255,255,.16) var(--p,40%))}
.s4-range input::-moz-range-track{height:4px;border-radius:9999px;background:rgba(255,255,255,.16)}
.s4-range input::-moz-range-progress{height:4px;border-radius:9999px;background:#fff}
.s4-range input::-webkit-slider-thumb{-webkit-appearance:none;width:30px;height:30px;border-radius:9999px;background:#fff;margin-top:-13px;box-shadow:0 0 0 6px rgba(255,255,255,.1)}
.s4-range input::-moz-range-thumb{width:28px;height:28px;border:0;border-radius:9999px;background:#fff}
/* donut */
.s4-dwrap{display:grid;grid-template-columns:minmax(0,440px) 1fr;gap:clamp(28px,6vw,80px);align-items:center}
.s4-dsvg{width:100%;height:auto;display:block;overflow:visible;touch-action:manipulation}
.s4-dsvg path{cursor:pointer;transition:transform .45s cubic-bezier(.2,.8,.2,1),opacity .3s}
.s4-dleg{list-style:none;margin:0 0 26px;padding:0;display:flex;flex-direction:column;gap:2px}
.s4-dleg button{appearance:none;background:none;border:1px solid transparent;border-radius:9999px;color:var(--mu);font:500 15px/1.3 "S4I",Inter,sans-serif;display:flex;align-items:center;gap:12px;width:100%;min-height:46px;padding:8px 18px;cursor:pointer;text-align:left;transition:background .2s,border-color .2s}
.s4-dleg button:hover{background:rgba(255,255,255,.04)}
.s4-dleg button.on{border-color:var(--ln2);background:rgba(255,255,255,.05)}
.s4-dleg button i{width:10px;height:10px;border-radius:50%;flex:none}
.s4-dleg button b{margin-left:auto;font:700 16px/1 "S4M",Montserrat,sans-serif;color:var(--fg);font-variant-numeric:tabular-nums}
.s4-dleg button.on{color:#fff}
.s4-dleg button.own span::after{content:"This story";margin-left:10px;font:600 9.5px/1 "S4M",Montserrat,sans-serif;letter-spacing:.16em;text-transform:uppercase;color:var(--mu2)}
.s4-dtop a{display:block;text-decoration:none;padding:12px 0 0;font:600 15px/1.4 "S4M",Montserrat,sans-serif;color:#d7dae2}
.s4-dtop a:hover{color:#fff}
.s4-dtop a small{display:block;font:500 12px/1.4 "S4I",Inter,sans-serif;color:var(--mu2);margin-bottom:2px;letter-spacing:.04em}
.s4-dtop p{margin:0;color:var(--mu);font-size:14px}
/* map */
.s4-mapbleed{position:relative;height:clamp(340px,56vw,620px);background:#0b0e16}
.s4-mapbleed::before,.s4-mapbleed::after{content:"";position:absolute;left:0;right:0;height:90px;z-index:2;pointer-events:none}
.s4-mapbleed::before{top:0;background:linear-gradient(#05060a,rgba(5,6,10,0))}
.s4-mapbleed::after{bottom:0;background:linear-gradient(rgba(5,6,10,0),#05060a)}
.s4-mapbar{position:absolute;left:0;right:0;bottom:22px;z-index:3;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;pointer-events:none;max-width:1180px;margin:0 auto;padding:0 var(--gut)}
.s4-mapbar>*{pointer-events:auto}
.s4-mapbar>span{display:inline-flex;align-items:center;gap:8px;font-size:14px;color:#d7dae2}
.s4-pin{width:18px;height:18px;border-radius:50%;background:#fff;box-shadow:0 0 0 4px rgba(255,255,255,.18);position:relative}
.s4-pin::after{content:"";position:absolute;inset:-14px;border-radius:50%;border:1.5px solid #fff;animation:s4pulse 2.4s ease-out infinite}
.s4-pin.hot{background:var(--red);box-shadow:0 0 0 4px rgba(229,72,77,.25)}.s4-pin.hot::after{border-color:var(--red)}
.s4-area{width:220px;height:220px;border-radius:50%;background:radial-gradient(circle,rgba(255,255,255,.22),rgba(255,255,255,0) 70%);border:1px dashed rgba(255,255,255,.35)}
.s4-area.hot{background:radial-gradient(circle,rgba(229,72,77,.3),rgba(229,72,77,0) 70%);border-color:rgba(229,72,77,.6)}
/* what to do: type on the page, a single rule */
.s4-todo-b{border-left:2px solid #fff;padding:4px 0 4px clamp(20px,3vw,36px);display:flex;flex-direction:column;gap:22px}
.s4-todo-b.s4-hot{border-left-color:var(--red)}
.s4-todo-t{font:600 clamp(20px,2.2vw,27px)/1.45 "S4M",Montserrat,sans-serif;margin:0;letter-spacing:-.01em}
.s4-todo-b .s4-wl{margin:22px 0 0;line-height:1.5}
.s4-wea{margin:0;color:#c4c8d0;font-size:16px;line-height:1.6;font-style:italic}
/* timeline */
.s4-tlist{list-style:none;margin:0;padding:0;position:relative}
.s4-tlist::before{content:"";position:absolute;left:96px;top:10px;bottom:10px;width:1px;background:linear-gradient(var(--ln2),var(--ln2) 85%,transparent)}
.s4-tlist li{display:grid;grid-template-columns:76px 1fr;gap:40px;padding:0 0 44px;position:relative}
.s4-tlist li::before{content:"";position:absolute;left:91px;top:9px;width:11px;height:11px;border-radius:50%;background:#05060a;border:1.5px solid #fff}
.s4-tlist time{font:700 16px/1.4 "S4M",Montserrat,sans-serif;color:#d7dae2;text-align:right;font-variant-numeric:tabular-nums}
.s4-tlist time small{display:block;color:var(--mu2);font-size:10px;letter-spacing:.14em}
.s4-tlh{margin:0;font:600 clamp(18px,1.9vw,22px)/1.35 "S4M",Montserrat,sans-serif;color:var(--fg)}
.s4-tls{margin:4px 0 0;color:var(--mu);font-size:15px}
.s4-tlist li.s4-now::before{background:#fff;box-shadow:0 0 0 6px rgba(255,255,255,.12)}
.s4-tlist li.s4-now time{color:#fff}
/* sources */
.s4-srclist{list-style:none;margin:0;padding:0;border-top:1px solid var(--ln)}
.s4-srclist a{display:flex;align-items:center;gap:14px;padding:20px 0;border-bottom:1px solid var(--ln);text-decoration:none;transition:padding .25s}
.s4-srclist a:hover{padding-left:8px}
.s4-srcn{font:600 clamp(17px,1.8vw,21px)/1.25 "S4M",Montserrat,sans-serif;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.s4-srch{font-size:13px;color:var(--mu2);margin-left:auto;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:40%}
.s4-srclist .s4-i{color:var(--mu)}
/* keep going */
.s4-more{padding-bottom:24px}
/* Matt Dec 5 2026 t602u: Next story is a normal card, not a stadium/pill button. Do not set border-radius:9999px on .s4-next. */
.s4-next{display:grid;grid-template-columns:1fr auto;grid-template-areas:"l a" "h a" "m a";gap:10px 20px;align-items:center;text-decoration:none;box-sizing:border-box;width:100%;border-radius:16px;border:1px solid var(--bn-pill-bd,rgba(255,255,255,.7));background:rgba(5,6,10,.66);color:#F2F2F4!important;padding:18px 20px;margin:0 0 22px;transition:background-color .18s,border-color .18s,transform .18s;-webkit-tap-highlight-color:transparent}
.s4-next:active{transform:scale(.99);border-color:#F2F2F4}
@media (hover:hover) and (pointer:fine){.s4-next:hover{border-color:#F2F2F4;background:rgba(255,255,255,.06)}.s4-next:hover .s4-nexta{background:#F2F2F4;color:#05060a;border-color:#F2F2F4}}
.s4-next:focus-visible{outline:2px solid #fff;outline-offset:3px}
.s4-nextl{grid-area:l;font:600 11px/1 Inter,system-ui,sans-serif;letter-spacing:.14em;text-transform:uppercase;color:rgba(242,242,244,.72)}
.s4-nexth{grid-area:h;font:700 clamp(18px,2.4vw,28px)/1.25 "S4M",Montserrat,sans-serif;letter-spacing:-.02em}
.s4-nextm{grid-area:m;font-size:13px;color:var(--mu)}
.s4-nexta{grid-area:a;width:40px;height:40px;border-radius:9999px;border:1px solid var(--bn-pill-bd,rgba(255,255,255,.7));background:transparent;color:#F2F2F4;display:flex;align-items:center;justify-content:center;transition:background-color .18s,color .18s,border-color .18s}
.s4-nexta .s4-i{width:16px;height:16px}
.s4-acts{margin:0}
.s4-relrow{display:grid;grid-template-columns:repeat(4,1fr);gap:36px}
.s4-rel{display:flex;flex-direction:column;gap:16px;text-decoration:none;border-top:1px solid var(--ln2);padding:22px 0 0;transition:border-color .2s}
.s4-rel:hover{border-top-color:#fff}
.s4-rel:hover .s4-relh{color:#fff}
.s4-relr{font:700 40px/1 "S4M",Montserrat,sans-serif;letter-spacing:-.04em}
.s4-relr.s4-hot{color:var(--red)}
.s4-relb{display:flex;flex-direction:column;gap:8px}
.s4-relm{font:600 10.5px/1.3 "S4M",Montserrat,sans-serif;letter-spacing:.16em;text-transform:uppercase;color:var(--mu2)}
.s4-relh{font:600 16px/1.4 "S4M",Montserrat,sans-serif;color:#d7dae2;transition:color .2s}
.s4-relt{font-size:12.5px;color:var(--mu)}
.s4-tags{display:flex;flex-wrap:wrap;gap:8px;justify-content:center;margin:0 0 30px}
.s4-tag{display:inline-flex;align-items:center;height:32px;padding:0 14px;border-radius:9999px;border:1px solid var(--ln);color:#c4c8d0;font-size:13px}
.s4-foot{padding:96px 0 40px}
.s4-cred{font-size:12px;color:var(--mu2);margin:0 0 14px;line-height:1.6}
.s4-cred a{color:var(--mu)}
.s4-prev{font-size:12px;color:var(--mu2);margin:0;display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:center}.s4 a.s4-pill-xs{cursor:pointer;text-decoration:none}
.s4 .maplibregl-ctrl-attrib,.s4 .maplibregl-ctrl-logo{display:none!important}
.s4 .maplibregl-canvas{outline:none}
.s4-js .s4-rv{opacity:0;transform:translateY(22px);transition:opacity .9s cubic-bezier(.2,.8,.2,1),transform .9s cubic-bezier(.2,.8,.2,1)}
.s4-js .s4-rv.s4-in{opacity:1;transform:none}
.s4-prog{position:fixed;left:0;top:0;height:2px;width:100%;transform-origin:0 50%;transform:scaleX(0);background:#fff;z-index:2500;pointer-events:none}
.s4-prog.hot{background:var(--red)}
@media (max-width:1024px){.s4-relrow{grid-template-columns:repeat(2,1fr)}.s4-arcwrap,.s4-dwrap{grid-template-columns:1fr}.s4-dsvg,.s4-arc{max-width:520px;margin:0 auto}}
@media (max-width:700px){
 .s4-hero{min-height:88svh}
 .s4-hero.s4-hero-x7{min-height:0}
 .s4-hc{padding-top:96px}
 .s4-hcap{top:72px;right:auto;left:var(--gut);max-width:calc(100vw - 2*var(--gut));text-align:left;font-size:9px}
 .s4-scroll{display:none}
 .s4-ws-row{display:flex;overflow-x:auto;scroll-snap-type:x mandatory;gap:26px;margin:0 calc(-1*var(--gut));padding:0 var(--gut) 4px;scrollbar-width:none;scroll-padding:0 var(--gut)}
 .s4-ws-row::-webkit-scrollbar{display:none}
 .s4-w{flex:0 0 74%;scroll-snap-align:start}
 .s4-st-grid{grid-template-columns:1fr 1fr;gap:40px 24px}
 .s4-st-grid>.s4-st:last-child:nth-child(odd){grid-column:1/-1}
 .s4-sv{font-size:52px}
 .s4-sv.s4-sv-t{font-size:30px}
 .s4-ph{flex-basis:84vw}
 .s4-srch{display:none}
 .s4-relrow{display:flex;overflow-x:auto;scroll-snap-type:x mandatory;gap:26px;margin:0 calc(-1*var(--gut));padding:0 var(--gut) 4px;scrollbar-width:none;scroll-padding:0 var(--gut)}
 .s4-relrow::-webkit-scrollbar{display:none}
 .s4-rel{flex:0 0 74%;scroll-snap-align:start}
 .s4-imp li{grid-template-columns:44px 1fr}.s4-imp span{font-size:22px}
 .s4-tlist::before{left:70px}.s4-tlist li{grid-template-columns:56px 1fr;gap:28px}.s4-tlist li::before{left:65px}
 .s4-pills .s4-pill{flex:1 1 auto}
 .s4-acts .s4-pill,.s4-pills-c .s4-pill{flex:1 1 100%}
 .s4-next{padding:16px 16px;gap:8px 14px;border-radius:16px}
 .s4-mapbar{flex-direction:column;align-items:flex-start}
}
@media (prefers-reduced-motion:reduce){.s4-himg{animation:none;transform:none}.s4-js .s4-rv{opacity:1;transform:none;transition:none}.s4-dot::after,.s4-pin::after,.s4-scroll i{animation:none}}
"""

JS = r"""
(function(){
var D=document,W=window,art=D.querySelector(".s4");if(!art)return;
var RM=W.matchMedia&&W.matchMedia("(prefers-reduced-motion: reduce)").matches;
D.documentElement.classList.add("s4-js");art.classList.add("s4-js");
var hot=!!art.querySelector(".s4-chip.s4-rank.s4-hot");
/* reading progress */
var pg=D.createElement("div");pg.className="s4-prog"+(hot?" hot":"");D.body.appendChild(pg);
function onScroll(){var h=D.documentElement,m=h.scrollHeight-h.clientHeight;pg.style.transform="scaleX("+(m>0?Math.min(1,h.scrollTop/m):0)+")"}
addEventListener("scroll",onScroll,{passive:true});onScroll();
/* relative times */
function ago(iso){var t=Date.parse(iso);if(!t)return"";var m=Math.max(0,Math.round((Date.now()-t)/60000));
 return m<1?"just now":m<60?m+" min ago":m<1440?Math.floor(m/60)+" h "+(m%60?m%60+" min ":"")+"ago":Math.floor(m/1440)+" d ago"}
function tick(){
 D.querySelectorAll(".s4-live[data-ago]").forEach(function(e){var s=ago(e.getAttribute("data-ago"));if(s)e.querySelector("span").textContent="Updated "+s});
 D.querySelectorAll(".s4-relt [data-ago]").forEach(function(e){e.textContent=ago(e.getAttribute("data-ago"))});
 D.querySelectorAll(".s4-status[data-ends]").forEach(function(e){var en=Date.parse(e.getAttribute("data-ends")),st=Date.parse(e.getAttribute("data-start"))||0,n=Date.now(),
  lab=e.getAttribute("data-label")||e.textContent;e.setAttribute("data-label",lab);
  if(n<en&&n>=st){var m=Math.ceil((en-n)/60000);e.classList.add("s4-on");e.innerHTML='<i class="s4-dot"></i>'+lab+" · in effect, "+m+" min left"}
  else if(n>=en){e.classList.remove("s4-on");e.textContent=lab+" · ended "+new Intl.DateTimeFormat("en-US",{timeZone:"America/New_York",hour:"numeric",minute:"2-digit"}).format(new Date(en))+" ET";e.setAttribute("data-ended","1")}});
 var nl=D.querySelector("[data-nowline]");if(nl){var u=D.querySelector(".s4-live[data-ago]"),ended=D.querySelector(".s4-status[data-ended]");
  nl.textContent=ended?"Alert period over · last update "+ago(u.getAttribute("data-ago")):"Last update "+(u?ago(u.getAttribute("data-ago")):"")}
}
tick();setInterval(tick,30000);
/* reveal + count-up */
function count(el){var to=+el.getAttribute("data-count");if(!(to>0)||RM)return;var suf=el.textContent.replace(/^[\d,.]+/,""),t0=null;
 function f(ts){if(!t0)t0=ts;var p=Math.min(1,(ts-t0)/1100),e=1-Math.pow(1-p,3);el.textContent=Math.round(to*e).toLocaleString("en-US")+suf;if(p<1)requestAnimationFrame(f)}
 requestAnimationFrame(f)}
var io="IntersectionObserver" in W?new IntersectionObserver(function(es){es.forEach(function(x){if(x.isIntersecting){x.target.classList.add("s4-in");
 x.target.querySelectorAll&&x.target.querySelectorAll("[data-count]").forEach(count);io.unobserve(x.target)}})},{rootMargin:"0px 0px -8% 0px",threshold:.08}):null;
D.querySelectorAll(".s4-rv").forEach(function(e,i){if(io)io.observe(e);else e.classList.add("s4-in")});
/* share */
D.querySelectorAll("[data-copy]").forEach(function(b){b.addEventListener("click",function(){var u=b.getAttribute("data-copy"),s=b.querySelector("span"),o=s.textContent;
 (navigator.clipboard?navigator.clipboard.writeText(u):Promise.reject()).then(function(){s.textContent="Link copied"},function(){prompt("Copy this link",u)}).then(function(){setTimeout(function(){s.textContent=o},1800)})})});
var sh=D.querySelector("[data-share]");if(sh&&navigator.share){sh.hidden=false;sh.addEventListener("click",function(){navigator.share({title:D.title,url:"https://blackout.network/wire/"+art.getAttribute("data-cid")}).catch(function(){})})}
/* ---------- native charts (drawn straight onto the page) ---------- */
var S={};try{S=JSON.parse((D.getElementById("s4_data")||{}).textContent||"{}")||{}}catch(e){}
var C=S.chart,NS="http://www.w3.org/2000/svg";
function el(n,a,p){var e=D.createElementNS(NS,n);for(var k in a)e.setAttribute(k,a[k]);if(p)p.appendChild(e);return e}
function esc(s){return String(s==null?"":s).replace(/[&<>"]/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]})}
var fmtH=new Intl.DateTimeFormat("en-US",{timeZone:"America/New_York",hour:"numeric"}),fmtD=new Intl.DateTimeFormat("en-US",{timeZone:"America/New_York",weekday:"short",hour:"numeric",minute:"2-digit"});
/* rank arc: drag to scrub 0..10 */
var arc=D.getElementById("s4_arc");
if(arc){var R0=+arc.getAttribute("data-rank"),cx=160,cy=168,rad=128,segs=[],names=(C&&C.names)||{},ranks=(C&&C.ranks)||null;
 function pt(a,r){return[cx+r*Math.cos(a),cy-r*Math.sin(a)]}
 for(var i=0;i<=10;i++){var a0=Math.PI-(i/11)*Math.PI-.02,a1=Math.PI-((i+1)/11)*Math.PI+.02,p0=pt(a0,rad),p1=pt(a1,rad);
  segs.push(el("path",{d:"M"+p0[0].toFixed(1)+" "+p0[1].toFixed(1)+" A"+rad+" "+rad+" 0 0 1 "+p1[0].toFixed(1)+" "+p1[1].toFixed(1),fill:"none","stroke-width":16,"stroke-linecap":"butt"},arc));
  var lp=pt(Math.PI-((i+.5)/11)*Math.PI,rad+22),t=el("text",{x:lp[0].toFixed(1),y:(lp[1]+4).toFixed(1),"text-anchor":"middle","font-size":11,"font-weight":600,fill:"#6b717b","font-family":"S4M,Montserrat,sans-serif"},arc);t.textContent=i}
 var own=pt(Math.PI-((R0+.5)/11)*Math.PI,rad-17);el("circle",{cx:own[0].toFixed(1),cy:own[1].toFixed(1),r:3,fill:"#9aa0a8"},arc);
 var big=el("text",{x:cx,y:cy-14,"text-anchor":"middle","font-size":76,"font-weight":700,"letter-spacing":"-3",fill:"#fff","font-family":"S4M,Montserrat,sans-serif"},arc);
 var knob=el("circle",{r:13,fill:"#05060a","stroke-width":3},arc);
 var al=D.getElementById("s4_arcl"),as=D.getElementById("s4_arcs");
 function setR(v){v=Math.max(0,Math.min(10,v));var hotv=v>=7;
  segs.forEach(function(s,i){var on=i<=v;s.setAttribute("stroke",i>=7?(on?"#e5484d":"rgba(229,72,77,.22)"):(on?"#ffffff":"rgba(255,255,255,.13)"))});
  var kp=pt(Math.PI-((v+.5)/11)*Math.PI,rad);knob.setAttribute("cx",kp[0].toFixed(1));knob.setAttribute("cy",kp[1].toFixed(1));knob.setAttribute("stroke",hotv?"#e5484d":"#fff");
  big.textContent=v;big.setAttribute("fill",hotv?"#e5484d":"#fff");al.textContent=names[v]||names[String(v)]||"";arc.setAttribute("aria-valuenow",v);
  var n=ranks?ranks[v]:null;as.textContent=(v===R0?"This story's rank. ":"")+(n!=null?(n===1?"1 story":n+" stories")+" on the Wire ranked "+v+" in the last "+((C&&C.win)||24)+" hours.":"")}
 function fromEv(e){var b=arc.getBoundingClientRect(),x=(e.clientX-b.left)/b.width*320,y=(e.clientY-b.top)/b.height*190,a=Math.atan2(cy-y,x-cx);if(a<0)a=x<cx?Math.PI:0;
  return Math.round(Math.min(10.49,Math.max(0,(Math.PI-a)/Math.PI*11-.5)))}
 var drag=false;arc.addEventListener("pointerdown",function(e){drag=true;try{arc.setPointerCapture(e.pointerId)}catch(_){}setR(fromEv(e))});
 arc.addEventListener("pointermove",function(e){if(drag)setR(fromEv(e))});
 ["pointerup","pointercancel","lostpointercapture"].forEach(function(t){arc.addEventListener(t,function(){if(drag){drag=false;setTimeout(function(){setR(R0)},2600)}})});
 arc.addEventListener("keydown",function(e){var v=+arc.getAttribute("aria-valuenow");if(e.key==="ArrowRight"||e.key==="ArrowUp"){setR(v+1);e.preventDefault()}if(e.key==="ArrowLeft"||e.key==="ArrowDown"){setR(v-1);e.preventDefault()}});
 setR(R0)}
/* hourly bars: drag/tap to scrub, slider sets the window */
var bw=D.getElementById("s4_bars");
if(bw&&C){var H=C.hours,N=H.length,span=N,sel=-1,rng=D.getElementById("s4_span"),ro=D.getElementById("s4_spanv"),bn=D.getElementById("s4_barn"),bt=D.getElementById("s4_bart"),bh=D.getElementById("s4_barh"),rects=[];
 function draw(){bw.innerHTML="";var w=bw.clientWidth||600,h=bw.clientHeight||220,lo=N-span,vis=H.slice(lo),mx=1,lb=22;vis.forEach(function(x){mx=Math.max(mx,x.n)});
  var svg=el("svg",{viewBox:"0 0 "+w+" "+h,preserveAspectRatio:"none","aria-hidden":"true"},bw),step=w/vis.length,gap=Math.max(1.5,Math.min(6,step*.28)),bwid=step-gap;
  el("line",{x1:0,x2:w,y1:h-lb+.5,y2:h-lb+.5,stroke:"rgba(255,255,255,.16)"},svg);
  rects=vis.map(function(x,i){var bh_=x.n?Math.max(3,(h-lb-26)*x.n/mx):1.5,X=i*step+gap/2;
   var r=el("rect",{x:X.toFixed(1),y:(h-lb-bh_).toFixed(1),width:Math.max(1,bwid).toFixed(1),height:bh_.toFixed(1),rx:Math.min(4,bwid/2).toFixed(1),fill:"rgba(255,255,255,.26)"},svg);
   var every=span<=8?1:span<=16?2:span<=30?4:8;if((lo+i)%every===0){var t=el("text",{x:(X+bwid/2).toFixed(1),y:h-5,"text-anchor":"middle","font-size":10.5,fill:"#6b717b","font-family":"S4I,Inter,sans-serif"},svg);t.textContent=fmtH.format(new Date(x.t)).replace(" ","").toLowerCase()}
   if(lo+i===C.mark){el("circle",{cx:(X+bwid/2).toFixed(1),cy:(h-lb-bh_-10).toFixed(1),r:3.5,fill:art.querySelector(".s4-rank.s4-hot")?"#e5484d":"#fff"},svg)}
   return r});
  if(sel<lo)sel=C.mark>=lo?C.mark:N-1;pick(sel)}
 function pick(gi){sel=gi;var lo=N-span;rects.forEach(function(r,i){r.setAttribute("fill",lo+i===gi?"#ffffff":"rgba(255,255,255,.26)")});
  var x=H[gi];if(!x)return;bn.textContent=x.n;bt.textContent=(x.n===1?"story":"stories")+" in the hour from "+fmtD.format(new Date(x.t))+" ET"+(gi===C.mark?" · this story":"");
  if(x.top&&x.top[0]){bh.textContent=x.top[0].h;bh.href=(art.getAttribute("data-base")||"/preview/story/")+x.top[0].id;bh.style.visibility="visible"}else{bh.textContent="";bh.style.visibility="hidden"}}
 function at(e){var b=bw.getBoundingClientRect(),i=Math.floor((e.clientX-b.left)/b.width*span);return N-span+Math.max(0,Math.min(span-1,i))}
 var down=false;bw.addEventListener("pointerdown",function(e){down=true;pick(at(e))});bw.addEventListener("pointermove",function(e){if(down||e.pointerType==="mouse")pick(at(e))});
 ["pointerup","pointercancel","pointerleave"].forEach(function(t){bw.addEventListener(t,function(){down=false})});
 function setSpan(){if(rng){span=+rng.value;ro.textContent="Last "+span+" hours";rng.style.setProperty("--p",((span-3)/Math.max(1,N-3)*100)+"%")}draw()}
 if(rng)rng.addEventListener("input",setSpan);setSpan();var rt;addEventListener("resize",function(){clearTimeout(rt);rt=setTimeout(draw,150)})}
/* donut: tap a slice to pop it out */
var dn=D.getElementById("s4_donut");
if(dn&&C&&C.slices){var sl=C.slices,tot=0,hotS=!!art.querySelector(".s4-rank.s4-hot"),pal=["#ffffff","#c3c7cf","#979ca6","#6d727c","#4a4e57","#33363d"],pi=0;
 sl.forEach(function(s){tot+=s.n});
 sl.forEach(function(s){s.col=s.own?(hotS?"#e5484d":"#ffffff"):pal[Math.min(pal.length-1,++pi)]});
 var a=-Math.PI/2,R=128,r=80,paths=[],lg=D.getElementById("s4_dleg"),tp=D.getElementById("s4_dtop"),btns=[];
 var cn=el("text",{x:150,y:150,"text-anchor":"middle","font-size":46,"font-weight":700,fill:"#fff","font-family":"S4M,Montserrat,sans-serif","letter-spacing":"-2"},dn),
     cl=el("text",{x:150,y:176,"text-anchor":"middle","font-size":11,"font-weight":600,fill:"#9aa0a8","font-family":"S4M,Montserrat,sans-serif","letter-spacing":"1.5"},dn);
 sl.forEach(function(s,i){var f=s.n/tot,a1=a+f*Math.PI*2,big=f>.5?1:0,g=.012,b0=a+g,b1=a1-g;if(b1<b0)b1=b0+.001;
  function P(an,rr){return(150+rr*Math.cos(an)).toFixed(2)+" "+(150+rr*Math.sin(an)).toFixed(2)}
  var p=el("path",{d:"M"+P(b0,R)+" A"+R+" "+R+" 0 "+big+" 1 "+P(b1,R)+" L"+P(b1,r)+" A"+r+" "+r+" 0 "+big+" 0 "+P(b0,r)+"Z",fill:s.col,tabindex:0,role:"button","aria-label":s.label+", "+s.n},dn);
  s.mid=(a+a1)/2;a=a1;p.addEventListener("click",function(){pk(i)});p.addEventListener("keydown",function(e){if(e.key==="Enter"||e.key===" "){pk(i);e.preventDefault()}});paths.push(p);
  var li=D.createElement("li"),bt_=D.createElement("button");bt_.type="button";bt_.className=s.own?"own":"";bt_.innerHTML='<i style="background:'+s.col+'"></i><span>'+esc(s.label)+'</span><b>'+s.n+'</b>';
  bt_.addEventListener("click",function(){pk(i)});li.appendChild(bt_);lg.appendChild(li);btns.push(bt_)});
 function pk(i){var s=sl[i];paths.forEach(function(p,j){var on=j===i,dx=on?Math.cos(sl[j].mid)*12:0,dy=on?Math.sin(sl[j].mid)*12:0;p.style.transform="translate("+dx+"px,"+dy+"px)";p.style.opacity=on?1:.4});
  btns.forEach(function(b,j){b.classList.toggle("on",j===i)});cn.textContent=s.n;var lab=s.label.toUpperCase();cl.textContent=lab.length>22?lab.slice(0,21)+"…":lab;
  tp.innerHTML=s.top&&s.top.length?s.top.map(function(x){return'<a href="'+(art.getAttribute("data-base")||"/preview/story/")+esc(x.id)+'"><small>Rank '+x.r+'</small>'+esc(x.h)+'</a>'}).join(""):'<p>'+Math.round(s.n/tot*100)+'% of the last 24 hours, spread across smaller groups.</p>'}
 var o=0;sl.forEach(function(s,i){if(s.own)o=i});pk(o)}
/* photo album: swipe, tap to open full screen */
var ar=D.getElementById("s4_album");
if(ar){var figs=[].slice.call(ar.querySelectorAll(".s4-ph")),cnt=D.getElementById("s4_phc"),lb=D.getElementById("s4_lb"),lr=D.getElementById("s4_lbrow"),lc=D.getElementById("s4_lbc");
 function idx(row,items){var b=row.getBoundingClientRect(),c=b.left+b.width/2,best=0,bd=1e9;items.forEach(function(f,i){var r=f.getBoundingClientRect(),d=Math.abs(r.left+r.width/2-c);if(d<bd){bd=d;best=i}});return best}
 ar.addEventListener("scroll",function(){cnt.textContent=idx(ar,figs)+1},{passive:true});
 if(lb){lr.innerHTML=figs.map(function(f){var im=f.querySelector("img");return'<figure><div class="s4-lbi"><img src="'+esc(im.getAttribute("src"))+'" alt="'+esc(im.alt)+'"></div><figcaption>'+f.querySelector("figcaption").innerHTML+'</figcaption></figure>'}).join("");
  var lf=[].slice.call(lr.children),last=null;
  function lcount(){lc.textContent=(idx(lr,lf)+1)+" / "+lf.length}
  lr.addEventListener("scroll",lcount,{passive:true});
  function close(){lb.hidden=true;D.documentElement.style.overflow="";if(last)last.focus()}
  figs.forEach(function(f,i){f.querySelector("button").addEventListener("click",function(){last=this;lb.hidden=false;D.documentElement.style.overflow="hidden";lr.scrollLeft=lr.clientWidth*i;lcount();D.getElementById("s4_lbx").focus()})});
  D.getElementById("s4_lbx").addEventListener("click",close);
  D.addEventListener("keydown",function(e){if(lb.hidden)return;if(e.key==="Escape")close();if(e.key==="ArrowRight")lr.scrollBy({left:lr.clientWidth,behavior:"smooth"});if(e.key==="ArrowLeft")lr.scrollBy({left:-lr.clientWidth,behavior:"smooth"})});
  lb.addEventListener("click",function(e){if(e.target===lb)close()})}}
/* maps */
var maps=[].slice.call(D.querySelectorAll(".s4-map"));if(!maps.length)return;
function style(){var lbl="rgba(240,240,250,",halo="rgba(5,6,10,.92)",F=["Noto Sans Regular"],FB=["Noto Sans Bold"],nm=["coalesce",["get","name:en"],["get","name_en"],["get","name"]];
 return{version:8,glyphs:"https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",sources:{omt:{type:"vector",url:"https://tiles.openfreemap.org/planet"}},layers:[
 {id:"bg",type:"background",paint:{"background-color":"#1c2232"}},
 {id:"water",type:"fill",source:"omt","source-layer":"water",paint:{"fill-color":"#0a1322"}},
 {id:"coast",type:"line",source:"omt","source-layer":"water",paint:{"line-color":"rgba(160,190,230,.35)","line-width":["interpolate",["linear"],["zoom"],3,.4,10,1.1]}},
 {id:"landuse",type:"fill",source:"omt","source-layer":"landuse",minzoom:9,filter:["match",["get","class"],["residential","commercial","industrial","retail"],true,false],paint:{"fill-color":"#171c29","fill-opacity":.6}},
 {id:"road-major",type:"line",source:"omt","source-layer":"transportation",minzoom:5,filter:["match",["get","class"],["motorway","trunk","primary"],true,false],layout:{"line-cap":"round","line-join":"round"},paint:{"line-color":"rgba(240,240,250,.13)","line-width":["interpolate",["linear"],["zoom"],5,.3,10,1.2,16,7]}},
 {id:"admin-state",type:"line",source:"omt","source-layer":"boundary",minzoom:2.5,filter:["all",["==",["get","admin_level"],4],["!=",["get","maritime"],1]],paint:{"line-color":"rgba(240,240,250,.16)","line-width":1,"line-dasharray":[3,2]}},
 {id:"admin-country",type:"line",source:"omt","source-layer":"boundary",filter:["all",["==",["get","admin_level"],2],["!=",["get","maritime"],1]],paint:{"line-color":"rgba(240,240,250,.3)","line-width":1.2}},
 {id:"lbl-state",type:"symbol",source:"omt","source-layer":"place",minzoom:4,maxzoom:8,filter:["==",["get","class"],"state"],layout:{"text-field":nm,"text-font":F,"text-transform":"uppercase","text-letter-spacing":.22,"text-size":10},paint:{"text-color":lbl+".34)","text-halo-color":halo,"text-halo-width":1}},
 {id:"lbl-water",type:"symbol",source:"omt","source-layer":"water_name",filter:["match",["get","class"],["ocean","sea","bay","lake","strait","gulf"],true,false],layout:{"text-field":nm,"text-font":F,"text-size":11,"text-letter-spacing":.12,"text-max-width":8},paint:{"text-color":"rgba(150,180,220,.6)","text-halo-color":halo,"text-halo-width":1}},
 {id:"lbl-country",type:"symbol",source:"omt","source-layer":"place",maxzoom:7,filter:["==",["get","class"],"country"],layout:{"text-field":nm,"text-font":FB,"text-size":11,"text-transform":"uppercase","text-letter-spacing":.18,"text-max-width":8},paint:{"text-color":lbl+".55)","text-halo-color":halo,"text-halo-width":1.2}},
 {id:"lbl-island",type:"symbol",source:"omt","source-layer":"place",minzoom:3,filter:["match",["get","class"],["island","archipelago"],true,false],layout:{"text-field":nm,"text-font":F,"text-size":10.5,"text-max-width":8},paint:{"text-color":lbl+".55)","text-halo-color":halo,"text-halo-width":1.2}},
 {id:"lbl-village",type:"symbol",source:"omt","source-layer":"place",minzoom:4,filter:["match",["get","class"],["village"],true,false],layout:{"text-field":nm,"text-font":F,"text-size":10.5,"text-max-width":8},paint:{"text-color":lbl+".55)","text-halo-color":halo,"text-halo-width":1.2}},
 {id:"lbl-city",type:"symbol",source:"omt","source-layer":"place",minzoom:3,filter:["match",["get","class"],["city","town"],true,false],layout:{"text-field":nm,"text-font":F,"text-size":["interpolate",["linear"],["zoom"],4,10,10,13.5],"text-max-width":8,"symbol-sort-key":["coalesce",["get","rank"],20]},paint:{"text-color":lbl+".75)","text-halo-color":halo,"text-halo-width":1.3}}]}}
/* CD-110 (Matt 7:14 PM ET Dec 5): a pin offshore or in open country showed only the dot on black (all water or no label in a zoom 8.6 frame).
   After the first render, zoom out until real place labels are around the pin (at least LBL_MIN, never past zoom 2). */
var LBL_IDS=["lbl-city","lbl-village","lbl-island","lbl-country","lbl-water"],LBL_MIN=2;
function nLbl(m){try{return m.queryRenderedFeatures({layers:LBL_IDS}).length}catch(e){return LBL_MIN}}
function fitLabels(m,done){var tries=0;(function step(){if(nLbl(m)>=LBL_MIN||m.getZoom()<=2.05||tries++>10){done&&done();return}
 m.once("idle",step);m.jumpTo({zoom:Math.max(2,m.getZoom()-1.2)})})()}
function load(cb){if(W.maplibregl)return cb();var l=D.createElement("link");l.rel="stylesheet";l.href="/api/signal/maplibre-gl.css";D.head.appendChild(l);
 var s=D.createElement("script");s.src="/api/signal/maplibre-gl.js";s.onload=cb;D.head.appendChild(s)}
function bbox(g){var b=[180,90,-180,-90];(function w(c){if(typeof c[0]==="number"){b[0]=Math.min(b[0],c[0]);b[1]=Math.min(b[1],c[1]);b[2]=Math.max(b[2],c[0]);b[3]=Math.max(b[3],c[1])}else c.forEach(w)})(g.coordinates);return b}
function make(el){var lat=parseFloat(el.getAttribute("data-lat")),lon=parseFloat(el.getAttribute("data-lon")),radar=el.getAttribute("data-radar"),hotm=el.getAttribute("data-hot")==="1",
 prec=el.getAttribute("data-prec"),gj=S.geo||null;
 var isHero=el.classList.contains("s4-map-hero"),phone=innerWidth<=700;
 var m=new maplibregl.Map({container:el,style:style(),center:[isNaN(lon)?-95:lon,isNaN(lat)?35:lat],zoom:prec==="state"?5.2:(isHero?7:8.6),interactive:false,attributionControl:false,fadeDuration:0});
 m.on("load",function(){
  if(radar){m.addSource("radar",{type:"raster",tileSize:256,tiles:["https://mesonet.agron.iastate.edu/cache/tile.py/1.0.0/ridge::USCOMP-N0Q-"+radar+"/{z}/{x}/{y}.png"]});
   m.addLayer({id:"radar",type:"raster",source:"radar",paint:{"raster-opacity":.82,"raster-fade-duration":400,"raster-resampling":"linear"}},"admin-state")}
  if(gj){m.addSource("poly",{type:"geojson",data:{type:"Feature",geometry:gj,properties:{}}});
   m.addLayer({id:"poly-f",type:"fill",source:"poly",paint:{"fill-color":hotm?"#e5484d":"#ffffff","fill-opacity":.12}});
   m.addLayer({id:"poly-l",type:"line",source:"poly",paint:{"line-color":hotm?"#ff6b6f":"#ffffff","line-width":2.2}});
   var b=bbox(gj),H=el.clientHeight,Wd=el.clientWidth,pad=phone?{top:120,bottom:Math.round(H*.58),left:40,right:40}:(Wd<1200?{top:150,bottom:Math.round(H*.5),left:Math.round(Wd*.4),right:60}:{top:160,bottom:Math.round(H*.42),left:Math.round(Wd*.5),right:90});
   if(el.getAttribute("data-fit")==="1")pad={top:40,bottom:40,left:40,right:40};
   var cam=null;try{cam=m.cameraForBounds([[b[0],b[1]],[b[2],b[3]]],{padding:pad,maxZoom:9})}catch(e){}
   if(cam){m.jumpTo({center:cam.center,zoom:RM?cam.zoom:cam.zoom+.6});if(!RM)m.easeTo({center:cam.center,zoom:cam.zoom,duration:3800,easing:function(t){return 1-Math.pow(1-t,3)}})}}
  else if(!isNaN(lat)){var d=D.createElement("div");d.className=(prec==="state"?"s4-area":"s4-pin")+(hotm?" hot":"");new maplibregl.Marker({element:d}).setLngLat([lon,lat]).addTo(m);
   m.once("idle",function(){fitLabels(m,null)})}
 })}
var mo="IntersectionObserver" in W?new IntersectionObserver(function(es){es.forEach(function(x){if(x.isIntersecting){mo.unobserve(x.target);load(function(){try{make(x.target)}catch(e){}})}})},{rootMargin:"300px"}):null;
maps.forEach(function(el){if(mo)mo.observe(el);else load(function(){make(el)})});
})();
"""
