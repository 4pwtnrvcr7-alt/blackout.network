"""Press releases, promo copy, datelines and clean outlet names (Dec 4 2026, Matt t527u/t528u: "lots of this").

Pure functions, no network, no database, no state. Used by wire_block (Wire list, hub and depth ingest, pool), wire_qa_gate
(map, x7, x poster), story_v4 (story pages), wire_timeline (list cards) and hub_place (dateline place).

reason(title, summary, sources, links) -> why a story is a wire-service press release or promo / advice copy, else None.
    A genuine threat or emergency always wins: an official recall (FDA, USDA, CPSC, NHTSA, Health Canada ...), a release from a
    government agency or an emergency service, or a real emergency headline (killed, explosion, evacuation, outbreak ...).
dateline(text) -> "ROCHESTER, N.Y." from "ROCHESTER, N.Y., Dec. 4, 2026 /PRNewswire/ --" (or "WASHINGTON (AP) --"), else "".
strip_dateline(text) -> the text without datelines and wire boilerplate ("/PRNewswire/ --", "(BUSINESS WIRE) --", "(AP) --").
complete(text, limit) -> the text ended on a complete sentence, never mid-sentence; "" when no complete sentence is left.
clean_outlet(name) -> outlet name without internal feed labels ("PR Newswire energy (patent filter)" -> "PR Newswire").
Kill switch: BN_PRESS_RELEASE_FILTER=0 (the filter only; text clean-up stays on).
"""
import os, re

def on():
    return os.environ.get("BN_PRESS_RELEASE_FILTER", "1") != "0"

# ------------------------------------------------------------------ wire services
_WIRE_NAME = re.compile(
    r"\b(?:pr\s*newswire|prnewswire|business\s*wire|businesswire|globe\s*newswire|globenewswire|access\s*newswire|accessnewswire|accesswire|"
    r"pr\s*web|prweb|ein\s*(?:news|presswire)|einpresswire|ein\s*news\s*desk|newsfile(?:\s*corp)?|cision(?:\s*pr)?|canada\s*newswire|cnw\s*group|"
    r"marketwired|issuewire|send2press|openpr|prlog|pr\.com|24-7\s*press\s*release|newswire\.com|presswire|emailwire|pressadvantage|"
    r"webwire|big\s*news\s*network|abnewswire|ab\s*newswire|newsvoir|mena\s*fn|zex\s*pr\s*wire|pr\s*fire|pressat|pressreleasepoint|"
    r"press\s*release\s*(?:rocket|point|distribution))\b", re.I)
_WIRE_HOST = re.compile(
    r"(?:^|[/.@])(?:prnewswire\.com|prnewswire\.co\.uk|businesswire\.com|globenewswire\.com|accesswire\.com|accessnewswire\.com|prweb\.com|"
    r"einpresswire\.com|newsfilecorp\.com|cision\.com|newswire\.ca|marketwired\.com|issuewire\.com|send2press\.com|openpr\.com|prlog\.org|"
    r"24-7pressrelease\.com|newswire\.com|emailwire\.com|pressadvantage\.com|webwire\.com|abnewswire\.com|pr\.com|zexprwire\.com|"
    r"pressat\.co\.uk|pressreleasepoint\.com|einnews\.com)(?:[/:?#]|$)", re.I)
# a wire tag inside the first lines of the text: "/PRNewswire/", "(BUSINESS WIRE) --", "(GLOBE NEWSWIRE) --", "ACCESSWIRE", "/CNW/", "EIN Presswire"
_WIRE_TAG = re.compile(
    r"/\s*(?:PR\s*Newswire|PRNewswire(?:-[A-Za-z]+)?|CNW|Cision|ACCESSWIRE|ACCESS\s*Newswire|Newsfile|PRWeb|EINPresswire(?:\.com)?)\s*/"
    r"|\(\s*(?:BUSINESS\s*WIRE|GLOBE\s*NEWSWIRE|GLOBENEWSWIRE|ACCESSWIRE|ACCESS\s*Newswire|PRNewswire|PRWEB|EIN\s*Presswire|Newsfile|MARKETWIRED)\s*\)"
    r"|\bEIN\s*Presswire\b|\bPRNewswire\b|\bPR\s*Newswire\s*[-\u2014]|\bGLOBE\s*NEWSWIRE\b|\bACCESSWIRE\b|\bBusiness\s*Wire\s*[-\u2014]|\bNewsfile\s*Corp", re.I)

def is_wire_source(name):
    n = str(name or "")
    return bool(n and (_WIRE_NAME.search(n) or _WIRE_HOST.search(n)))

def has_wire_tag(text):
    return bool(_WIRE_TAG.search(str(text or "")[:900]))

# ------------------------------------------------------------------ what always stays
_GOV = re.compile(
    r"\b(?:U\.?S\.?\s+(?:Department|Dept\.?)\s+of|Department\s+of\s+(?:Health|Homeland|Justice|Transportation|Agriculture|Defense|State|Public\s+Safety|"
    r"Emergency|Environment|Energy|the\s+Interior|Natural\s+Resources|Corrections)|Food\s+and\s+Drug\s+Administration|FDA|USDA|FSIS|CPSC|"
    r"Consumer\s+Product\s+Safety\s+Commission|NHTSA|CDC|FEMA|DHS|FBI|DOJ|ATF|DEA|ICE|CBP|NTSB|FAA|EPA|NOAA|USGS|National\s+Weather\s+Service|"
    r"Health\s+Canada|CFIA|Attorney\s+General|U\.?S\.?\s+Attorney'?s\s+Office|U\.?S\.?\s+Marshals|Sheriff'?s\s+(?:Office|Department)|Police\s+Department|"
    r"State\s+Police|Highway\s+Patrol|Fire\s+(?:Department|District|Rescue)|Emergency\s+Management|Emergency\s+Services|Public\s+Health|Health\s+Department|"
    r"Department\s+of\s+Health|Ministry\s+of|Government\s+of|Governor'?s\s+Office|Office\s+of\s+the\s+Governor|World\s+Health\s+Organization|"
    r"City\s+of|County\s+of|Town\s+of|Border\s+Patrol|Coast\s+Guard|Secret\s+Service|Pentagon|National\s+Guard|Poison\s+Control)\b")
_RECALL = re.compile(r"\brecall(?:s|ed|ing)?\b|\bsafety\s+alert\b|\bpublic\s+health\s+alert\b|\bundeclared\b", re.I)
_REGULATOR = re.compile(
    r"\b(?:FDA|USDA|FSIS|CPSC|NHTSA|Health\s+Canada|CFIA|Consumer\s+Product\s+Safety|Food\s+and\s+Drug|Food\s+Safety\s+and\s+Inspection|"
    r"National\s+Highway\s+Traffic|undeclared|listeria|salmonella|e\.?\s?coli|botulism|choking\s+hazard|fire\s+hazard|laceration|burn\s+hazard|contaminat\w*)\b", re.I)
_EMERGENCY = re.compile(
    r"\b(?:killed|kills|dead|deaths?|died|dies|fatal\w*|shooting|shooter|gunman|stabb\w*|murder\w*|explosion|explodes|bomb\w*|evacuat\w*|"
    r"earthquake|tsunami|tornado|hurricane|wildfire|flood\w*|outbreak|epidemic|hostage|kidnap\w*|missile|airstrike|terror\w*|amber\s+alert|"
    r"boil[- ]water|shelter[- ]in[- ]place|train\s+derail\w*|plane\s+crash|building\s+collapse)\b", re.I)
_THREATISH = re.compile(r"\b(?:vulnerabilit\w*|exploit\w*|zero-?day|data\s+breach\w*|ransomware|malware|emergency\s+(?:patch|update|fix|order)|recall\w*|outbreak|cyber-?attack\w*|outage)\b", re.I)
_CYBER_EVENT = re.compile(r"\b(?:data\s+breach\w*|ransomware\s+attack|cyber-?attack|outage|zero-?day)\b", re.I)
# marketing verbs that turn a vendor's "ransomware" or "breach" headline back into a sales pitch
_PITCH = re.compile(
    r"\b(?:announces?|launch(?:es|ed)?|unveils?|introduces?|debuts?|partners?|partnership|collaborat\w+|expands?|appoints?|names|wins?|offers?|"
    r"protects?|prevents?|solutions?|platform|powered|innovative|leading provider|now available|new\s+(?:report|study|survey)|webinar|whitepaper|"
    r"explains?|outlines?|shares?\s+(?:tips|insights)|tips|guide|how\s+to|what'?s\s+in\s+a|why\s+you)\b", re.I)

def _official(title, text):
    head = (title or "") + " " + (text or "")[:160]
    return bool(_GOV.search(head))

def _recall(title, text):
    t = (title or "") + " " + (text or "")[:600]
    return bool(_RECALL.search(title or "") and _REGULATOR.search(t))

def _emergency(title):
    t = title or ""
    if _EMERGENCY.search(t):
        return True
    return bool(_CYBER_EVENT.search(t) and not _PITCH.search(t))

# ------------------------------------------------------------------ promo / advice copy that reaches the Wire without a wire tag
_ADVICE = re.compile(
    r"\b(?:explains?\s+(?:what|how|why|the)|outlines?\s+(?:how|what|why)|shares?\s+(?:tips|insights|advice)|offers?\s+(?:tips|advice|insights)|"
    r"tips\s+(?:for|to|on)|\d+\s+(?:tips|ways|signs|things|reasons|mistakes|benefits)|how\s+to\s+(?:choose|pick|select|find|hire|get|save|buy|spot|know)|"
    r"what\s+to\s+(?:look\s+for|consider|know\s+before)|what'?s\s+in\s+a\s+good|guide\s+to|buyer'?s\s+guide|checklist|best\s+practices|"
    r"benefits\s+of|signs\s+you\s+(?:need|should)|why\s+(?:you|your|every)\s+\w+\s+(?:needs?|should)|things\s+to\s+(?:know|consider)\s+before|"
    r"expert\s+(?:advice|tips|explains|weighs|says)|how\s+(?:much|long)\s+does\s+it\s+cost)\b", re.I)
_CORP = re.compile(
    r"^[A-Z0-9][\w&.,'()\- ]{2,70}?\s+(?:Announces?|Launch(?:es|ed)?|Unveils?|Introduces?|Debuts?|Celebrates?|Appoints?|Names?|Partners?\s+with|"
    r"Teams?\s+up\s+with|Expands?|Opens?|Hosts?|Wins?|Receives?|Completes?|Secures?|Selected|Recognized|Honored|Awarded|Joins|Welcomes|"
    r"Reports?\s+(?:Q[1-4]|first|second|third|fourth|fiscal)|Releases?|Showcases?|Presents?|Offers?|Delivers?|Achieves?|Earns?|Rolls?\s+Out|Commemorates?)\b", re.I)
_TICKER = re.compile(r"\((?:NASDAQ|NYSE|NYSE\s*American|TSX(?:-V)?|TSXV|CSE|LSE|ASX|OTC(?:QB|QX|\s*Pink)?|OTCMKTS|AMEX)\s*:\s*[A-Z.]{1,6}\)")
_PROMO_WORDS = re.compile(
    r"\b(?:sponsored|promoted\s+content|paid\s+(?:post|content)|advertorial|press\s+release|limited[- ]time\s+offer|special\s+offer|"
    r"free\s+(?:quote|consultation|estimate|trial)|call\s+(?:us\s+)?today|book\s+(?:now|today)|shop\s+now|order\s+now|grand\s+opening|"
    r"ribbon[- ]cutting|now\s+accepting|schedule\s+a\s+(?:free\s+)?(?:consultation|demo))\b", re.I)

def _promo(title, text):
    t = " ".join(str(title or "").split())
    if not t:
        return None
    body = str(text or "")[:700]
    if _ADVICE.search(t):
        return "advice piece"
    if _PROMO_WORDS.search(t):
        return "promo copy"
    if _CORP.match(t) and not _GOV.search(t):
        return "corporate announcement"
    if _TICKER.search(t) or _TICKER.search(body[:300]):
        return "company release"
    return None

def reason(title="", summary="", sources=None, links=None):
    """Why the story is a press release / promo (a string), or None when it may publish. Threats and emergencies always pass."""
    if not on():
        return None
    t = " ".join(str(title or "").split())
    s = " ".join(str(summary or "").split())
    names = []
    for x in sources or []:
        if isinstance(x, str) and x.strip():
            names.append(x)
    urls = []
    for l in links or []:
        if isinstance(l, dict):
            v = l.get("s") or l.get("source") or ""
            if v:
                names.append(str(v))
            u = l.get("u") or l.get("url") or ""
            if u:
                urls.append(str(u))
        elif isinstance(l, str) and l.strip():
            (urls if l.startswith("http") else names).append(l)
    wire = has_wire_tag(s) or has_wire_tag(t)
    if names and is_wire_source(names[0]):
        wire = True
    elif names and all(is_wire_source(n) for n in names):
        wire = True
    if urls and all(_WIRE_HOST.search(u) for u in urls):
        wire = True
    body = strip_dateline(s)
    if wire:
        if _official(t, body) or _recall(t, body) or _emergency(t):
            return None
        return "wire press release"
    why = _promo(t, s)
    if why:
        if _official(t, body) or _recall(t, body):
            return None
        if why in ("advice piece", "promo copy") and _emergency(t) and not _PITCH.search(t):
            return None
        if why in ("corporate announcement", "company release") and (_EMERGENCY.search(t) or _THREATISH.search(t)):
            return None
        return why
    return None

# ------------------------------------------------------------------ datelines and wire boilerplate
_MON = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
_CITYW = r"(?:St\.|Mt\.|Ft\.|St|[A-Z][A-Za-z'\u2019\-]+)"
_CITY = _CITYW + r"(?:\s+(?:de|del|la|le|of|on|upon|and|the|am|im|in)?\s*" + _CITYW + r"){0,3}"
_REGION = r"(?:[A-Z][A-Za-z]{0,6}\.?(?:\s?[A-Z][A-Za-z.]{0,5}\.?)?|[A-Z][A-Za-z]+(?:\s[A-Z][A-Za-z]+){0,2})"
_WIRE_BRACKET = r"(?:/\s*[A-Za-z0-9 .\-]{2,30}\s*/|\(\s*[A-Za-z0-9 .\-]{2,30}\s*\))"
# "ROCHESTER, N.Y., Dec. 4, 2026 /PRNewswire/ --"  /  "NEW YORK, Dec. 4, 2026 (GLOBE NEWSWIRE) --"  /  "LONDON, Dec. 4 -- "
_DL_DATE = re.compile(
    r"(?<![A-Za-z])(?P<city>" + _CITY + r")(?:,\s*(?P<reg>" + _REGION + r"))?,?\s+" + _MON + r"\.?\s+\d{1,2}(?:,?\s*\d{4})?\s*"
    r"(?:" + _WIRE_BRACKET + r"\s*(?:--|\u2014|\u2013|-|:)|(?:--|\u2014|\u2013))\s*")
# "WASHINGTON (AP) --", "PARIS (Reuters) -", "BEIJING (AFP) \u2014", "ROCHESTER, N.Y. (AP) \u2014"
_DL_AGENCY = re.compile(
    r"(?<![A-Za-z])(?P<city>" + _CITY + r")(?:,\s*(?P<reg>" + _REGION + r"))?\s*\(\s*(?:AP|Reuters|AFP|UPI|CNN|Bloomberg|EFE|dpa|ANSA|Xinhua|TASS|PA|CP|CNW|ABC|NBC|CBS|Fox)\s*\)\s*(?:--|\u2014|\u2013|-|:)\s*")
# "ROCHESTER, N.Y. \u2014 A man ..." (ALL-CAPS city, a state, a dash)
_CAPCITY = r"(?:ST\.\s|MT\.\s|FT\.\s)?[A-Z][A-Z'\u2019\-]{2,}(?:\s[A-Z][A-Z'\u2019\-]{1,}){0,3}"
_DL_CAPS = re.compile(r"(?<![A-Za-z])(?P<city>" + _CAPCITY + r"),\s*(?P<reg>" + _REGION + r")\s*(?:--|\u2014|\u2013)\s*")
_DL_TAGONLY = re.compile(r"\s*(?:" + _WIRE_BRACKET + r"|\bPRNewswire\b|\bGLOBE\s*NEWSWIRE\b|\bBUSINESS\s*WIRE\b)\s*(?:--|\u2014|\u2013)\s*", re.I)
_DL_AP = re.compile(r"\s*\((?:AP|Reuters|AFP|UPI)\)\s*(?:--|\u2014|\u2013|-)\s*")
_BOILER = re.compile(
    r"(?:\s*(?:\u2014|--|-)?\s*(?:Media\s+Contact|For\s+more\s+information|Contact:|SOURCE\s+[A-Z][\w &.,'\-]{2,60}|"
    r"Forward[- ]looking\s+statements?|About\s+[A-Z][\w &.,'\-]{2,50}\s*:?\s*$|View\s+original\s+content|Cision\s+View\s+original|"
    r"To\s+view\s+the\s+original\s+version\s+on\s+PR\s*Newswire)\b.*$)", re.I | re.S)
_SRC_TAG = re.compile(r"\s*(?:\u2026|\.\.\.)?\s*\bSOURCE\s+[A-Z][\w &.,'\-]{2,60}\s*$")

def _dl_ok(m):
    c = m.group("city") or ""
    if c.split()[0].lower() in {"the", "a", "an", "in", "on", "at", "by", "for", "of", "and", "but", "or", "with", "from", "as", "is", "was"}:
        return False
    return True

def dateline(text):
    """First dateline place in the text ("ROCHESTER, N.Y." / "NEW YORK" / "PARIS"), else ''."""
    s = " ".join(str(text or "").split())
    for rx in (_DL_DATE, _DL_AGENCY, _DL_CAPS):
        for m in rx.finditer(s):
            if not _dl_ok(m):
                continue
            c = m.group("city").strip()
            r = (m.group("reg") or "").strip()
            return (c + (", " + r if r else "")).strip()
    return ""

def strip_dateline(text):
    s = " ".join(str(text or "").split())
    if not s:
        return s
    for rx in (_DL_DATE, _DL_AGENCY, _DL_CAPS):
        s = rx.sub(lambda m: "" if _dl_ok(m) else m.group(0), s)
    s = _DL_TAGONLY.sub(" ", s)
    s = _DL_AP.sub(" ", s)
    s = _BOILER.sub("", s)
    s = _SRC_TAG.sub("", s)
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    return " ".join(s.split()).strip(" -\u2014\u2013")

# ------------------------------------------------------------------ never mid-sentence
_ABBR = {"mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "mt", "ft", "no", "vs", "etc", "inc", "corp", "co", "ltd", "llc", "gen", "col", "lt", "sgt", "capt",
         "gov", "sen", "rep", "rev", "hon", "approx", "est", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "u.s", "u.k", "u.n",
         "d.c", "n.y", "n.j", "n.c", "n.d", "n.h", "n.m", "s.c", "s.d", "r.i", "w.va", "a.m", "p.m", "e.g", "i.e", "fig", "dept", "univ", "ave", "blvd", "rd", "ala", "ariz",
         "ark", "calif", "colo", "conn", "del", "fla", "ga", "ill", "ind", "kan", "ky", "la", "mass", "md", "mich", "minn", "miss", "mo", "mont", "neb", "nev", "okla",
         "ore", "pa", "tenn", "tex", "va", "vt", "wash", "wis", "wyo", "sq", "mi", "km", "ph.d", "m.d", "b.c", "a.d", "al", "ca", "cal"}
_SPLIT = re.compile(r"(?<=[.!?])([\"'\u201d\u2019)\]]*)\s+(?=[\"'\u201c\u2018(\[]?[A-Z0-9])")

def sentences(text):
    """Abbreviation-safe sentence list (Dec. 4, N.Y., U.S., Inc., approx. do not end a sentence)."""
    s = " ".join(str(text or "").split())
    if not s:
        return []
    out, start = [], 0
    for m in _SPLIT.finditer(s):
        piece = s[start:m.start() + len(m.group(1))] if False else s[start:m.start()] + m.group(1)
        last = re.findall(r"([A-Za-z.]+)[.!?]$", piece.rstrip("\"')]\u201d\u2019"))
        w = (last[0] if last else "").lower().rstrip(".")
        if w in _ABBR or (len(w) == 1 and w.isalpha()) or re.fullmatch(r"(?:[a-z]\.)+[a-z]?", w + "."):
            if w in _ABBR or len(w) == 1:
                continue
        out.append(piece.strip()); start = m.end()
    tail = s[start:].strip()
    if tail:
        out.append(tail)
    return out

_TERM = re.compile(r"[.!?][\"'\u201d\u2019)\]]*$")
_ELL = re.compile(r"\s*(?:\u2026|\.{3,})\s*$")

def is_cut(text):
    """True when the text stops mid-sentence: an ellipsis, or a long run with no closing punctuation."""
    t = " ".join(str(text or "").split())
    if not t:
        return False
    if _ELL.search(t):
        return True
    return not _TERM.search(t) and len(t) >= 100

_DANGLE = re.compile(r"\b(?:a|an|the|of|in|on|at|to|for|from|by|with|and|or|but|as|is|are|was|were|be|been|that|which|who|whose|than|into|onto|over|under|about|"
                     r"after|before|during|between|including|such|this|these|those|its|their|his|her|our|your|not|has|have|had|will|would|could|should|can|may|might|then|because|while|when|where|if|so|also|only|just|more|most|some|any|all|each|per|via|up|off|out|being|until|since|than|how|what|why)$", re.I)

def complete(text, limit=0):
    """The text ending on a full sentence. Drops a trailing fragment and any ellipsis; "" when not one full sentence is left.
    limit > 0 also keeps the result within limit characters at a sentence boundary (the first sentence is kept whole)."""
    t = " ".join(str(text or "").split())
    if not t:
        return ""
    cut = bool(_ELL.search(t))
    t = _ELL.sub("", t).strip()
    ss = sentences(t)
    if not ss:
        return ""
    if cut or not _TERM.search(t):
        if len(ss) > 1:
            ss = ss[:-1]                       # a trailing fragment after at least one full sentence
        elif cut or len(t) >= 100 or _DANGLE.search(t):
            return ""                          # the only sentence is itself cut off
    if not ss:
        return ""
    if limit and limit > 0:
        out, n = [], 0
        for x in ss:
            if out and n + len(x) + 1 > limit:
                break
            out.append(x); n += len(x) + 1
        ss = out
    res = " ".join(ss).strip()
    if res and not _TERM.search(res):
        res += "."
    return res

# ------------------------------------------------------------------ outlet names
_FEED_LABEL = re.compile(
    r"\s*\((?:patent\s+filter|section|beat|rss|feed|api|filter(?:ed)?|[^)]*last\s+\d+\s+hours?|Federal\s+Register|[^)]*\bfilter\b[^)]*)\)", re.I)
_NEWSWIRE_SUFFIX = re.compile(r"^(?P<n>PR\s*Newswire|Business\s*Wire|GlobeNewswire|Globe\s*Newswire|Accesswire|ACCESS\s*Newswire|PRWeb|EIN\s*Presswire|Newsfile)\b.*$", re.I)

def clean_outlet(name):
    """A reader-facing outlet name: no '(patent filter)', no feed category, no 'Google News:' prefix, no long feed description."""
    n = " ".join(str(name or "").split())
    if not n:
        return n
    n = _FEED_LABEL.sub("", n)
    n = re.sub(r"\s+patent\s+filter\b", "", n, flags=re.I)
    m = _NEWSWIRE_SUFFIX.match(n)
    if m:
        n = m.group("n")
    n = re.sub(r"^Google\s+News\s*:\s*", "", n, flags=re.I)
    if ":" in n:
        head, tail = n.split(":", 1)
        if head.strip() and len(head.strip()) >= 3 and (tail.strip()[:1].islower() or len(tail) > 40):
            n = head
    n = re.sub(r"\s*(?:\(\s*\))\s*", " ", n)
    n = " ".join(n.split()).strip(" -:;,")
    return n or " ".join(str(name or "").split())
