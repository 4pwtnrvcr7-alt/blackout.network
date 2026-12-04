"""Headline quality gate (t482u / CD caption titles).

Every public story title must say what happened (actor + event + place where
known). Photo captions, alt text, photo credits and noun-phrase fragments are
rewritten from the story summary or body, or the story is dropped.

Also strips Spanish oil/water "bomba" (pump) collocations so they are not
read as "bomb" by the War & Conflict classifier.
"""
from __future__ import annotations

import re

# ------------------------------------------------------------------ pump vs bomb (Spanish "bomba" is both)
# "Una bomba extractora de petróleo" is a pump jack, not an explosive.
_PUMP = re.compile(
    r"\bbombas?\s+(?:extractor(?:a|as|es)?|sumergibles?|hidr[aá]ulicas?|centr[ií]fugas?|"
    r"de\s+(?:petr[oó]leo|aceite|agua|gasolina|calor|vac[ií]o|combustibles?|riego|"
    r"inyecci[oó]n|lodo|barro|aire|hormig[oó]n|concreto|bicicleta|bici|infusi[oó]n))\b"
    r"|\b(?:oil|gas|fuel|water|heat|sump|hydraulic|extraction)\s+pumps?\b"
    r"|\bpump(?:ing)?\s+jacks?\b",
    re.I,
)


def neutralize_pumps(text: str) -> str:
    """Replace pump collocations so bomb/bomba classifiers do not fire."""
    if not text:
        return text or ""
    return _PUMP.sub("pump", text)


# ------------------------------------------------------------------ caption / fragment detection
_PHOTO_PREFIX = re.compile(
    r"^\s*(?:"
    r"file\s+(?:photo|image|pic(?:ture)?)"
    r"|photo(?:\s*:|\s+credit|\s+courtesy)"
    r"|image\s*:"
    r"|(?:a|an)\s+(?:file\s+)?(?:photo|image|picture|pic)\s+of"
    r"|picture\s+of"
    r"|foto\s+de"
    r"|imagen\s+de"
    r"|courtesy\s+of"
    r"|getty(?:\s+images)?"
    r"|reuters\s*/"
    r"|afp\s*/"
    r"|ap\s+photo"
    r"|efe\s*/"
    r")\b",
    re.I,
)
_CREDIT_ONLY = re.compile(
    r"^\s*(?:AFP|AP|EFE|Getty(?:\s+Images)?|Reuters|Associated\s+Press|Photo(?:s)?)\s*"
    r"(?:/|\||-|—)?\s*(?:AFP|AP|EFE|Getty(?:\s+Images)?|Reuters)?\s*\.?\s*$",
    re.I,
)
_CREDIT_TAIL = re.compile(
    r"\s*(?:/\s*)?(?:AFP|AP Photo|Getty(?:\s+Images)?|Reuters|EFE|Photo:\s*.*)\s*$",
    re.I,
)

# Official / structured titles that are short but already say what happened.
_OFFICIAL = re.compile(
    r"^\s*(?:"
    r"(?:[A-Z]{2,8}:\s*)?M\s*\d(?:\.\d+)?\b"          # M 5.0 / USGS: M5.3
    r"|[A-Z]{2,5}-\d+"                                  # USN-9527-1, CVE-2026-...
    r"|CVE-\d+"
    r"|Level\s+\d"
    r"|(?:tornado|tsunami|flood|hurricane|gale|storm|heat|wind|blizzard|red\s+flag|"
    r"special\s+marine|storm|volcanic(?:\s+alert)?)\s+(?:warning|watch|advisory|alert|level)"
    r"|(?:warning|watch|advisory|alert)\s+issued"
    r")",
    re.I,
)

# Event verbs / verbal cues: a caption naming an object typically has none.
_VERB = re.compile(
    r"\b(?:"
    r"is|are|was|were|be|been|being|has|have|had|do|does|did|will|would|can|could|"
    r"may|might|must|shall|should|"
    r"kill|kills|killed|killing|die|dies|died|dying|hit|hits|hitting|"
    r"strike|strikes|struck|striking|fall|falls|fell|fallen|falling|"
    r"rise|rises|rose|risen|warn|warns|warned|warning|"
    r"arrest|arrests|arrested|explode|explodes|exploded|crash|crashes|crashed|"
    r"shoot|shoots|shot|attack|attacks|attacked|invade|invades|invaded|"
    r"fire|fires|fired|flood|floods|flooded|evacuate|evacuates|evacuated|"
    r"collapse|collapses|collapsed|sink|sank|sunk|hijack|hijacked|"
    r"raid|raids|raided|clash|clashes|protest|protests|elect|elected|"
    r"ban|bans|banned|sanction|sanctions|leak|leaks|leaked|"
    r"hack|hacks|hacked|breach|breaches|breached|outage|"
    r"spill|spills|spilled|erupt|erupts|erupted|issue|issues|issued|"
    r"launch|launches|launched|destroy|destroys|destroyed|"
    r"injure|injures|injured|wound|wounds|wounded|"
    r"charge|charges|charged|sentence|sentenced|convict|convicted|"
    r"missing|sought|target|targets|targeted|confirm|confirms|confirmed|"
    r"report|reports|reported|announce|announces|announced|"
    r"declare|declares|declared|cause|causes|caused|"
    r"trigger|triggers|triggered|spark|sparks|sparked|"
    r"block|blocks|blocked|cut|cuts|shut|shuts|close|closes|closed|"
    r"open|opens|opened|take|takes|took|taken|say|says|said|"
    r"tell|tells|told|respond|responds|responded|detect|detects|detected|"
    r"increase|increases|increased|decrease|decreases|decreased|"
    r"drench|drenches|drenched|graduate|graduates|graduated|"
    r"hit|miss|misses|missed|find|finds|found|search|searches|"
    r"stop|stops|stopped|start|starts|started|begin|begins|began|"
    r"end|ends|ended|continue|continues|continued|"
    r"order|orders|ordered|urge|urges|urged|seek|seeks|sought|"
    r"win|wins|won|lose|loses|lost|drop|drops|dropped|"
    r"surge|surges|surged|plunge|plunges|plunged|"
    r"cae|caen|cayó|cayo|mata|matan|mató|mato|hiere|muere|mueren|murió|murio|"
    r"explota|estalla|arresta|advierte|hunde|choca|ataca|dispara|evacua|"
    r"lanza|cae|golpea|mata|desaloj"
    r")\b",
    re.I,
)

_ARTICLE = re.compile(
    r"^(?:An?|The|Una|Un|La|El|Los|Las|Le|Les|Des|Der|Die|Das)\b",
    re.I,
)


def _words(t: str) -> list[str]:
    return re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9']+", t or "")


def _norm(t: str) -> str:
    t = re.sub(r"<[^>]+>", " ", t or "")
    t = re.sub(r"\s+", " ", t).strip()
    t = _CREDIT_TAIL.sub("", t).strip()
    return t


def is_caption_title(title: str) -> bool:
    """True when the title is a photo caption, alt text, credit, or event-less noun phrase."""
    t = _norm(title)
    if not t:
        return True
    if _OFFICIAL.search(t):
        return False
    if _PHOTO_PREFIX.search(t) or _CREDIT_ONLY.search(t):
        return True
    # "An oil extraction pump." / "Una bomba extractora de petróleo."
    # Caption style: leading article, trailing period, no event verb, short noun phrase.
    words = _words(t)
    if _VERB.search(t):
        return False
    if t.endswith(".") and _ARTICLE.search(t) and 2 <= len(words) <= 10:
        return True
    return False


# Market-price moves with no kinetic event do not belong on the Wire (HUBJUNK already
# lists "oil prices"; this catches the rewritten summary form too).
_MARKET = re.compile(
    r"\b(?:brent|wti|crude|nasdaq|dow(?:\s+jones)?|s&p(?:\s*500)?|ftse|nikkei|"
    r"(?:oil|gas|gold|silver|copper)\s+pric(?:e|es)|barrel\s+of|"
    r"share\s+pric(?:e|es)|stock\s+market)\b",
    re.I,
)
_PRICE_MOVE = re.compile(
    r"\b(?:fell|fell\s+by|fell\s+\d|rose|rose\s+by|gained|lost|tumbled|slid|"
    r"rallied|rebounded|closed|traded|down\s+\d|up\s+\d|%\s+to|"
    r"cayó|cayo|caen|cae|subió|subio|sube|baja|bajó|bajo)\b",
    re.I,
)
_KINETIC = re.compile(
    r"\b(?:kill|killed|dead|death|injur|wounded|missile|airstrike|air\s+strike|"
    r"bomb(?:ing|ed|s)?\b|explod|shelling|troops|invasion|shoot|shot|"
    r"attack(?:ed|s)?|hostage|evacuat|earthquake|hurricane|tornado|outbreak)\b",
    re.I,
)


def is_market_only(title: str, summary: str = "") -> bool:
    blob = f"{title or ''} {summary or ''}"
    if _KINETIC.search(neutralize_pumps(blob)):
        return False
    return bool(_MARKET.search(blob) and _PRICE_MOVE.search(blob))


# ------------------------------------------------------------------ rewrite from summary / body
_SENT = re.compile(r"(?s)(.+?[.!?])(?:\s+|$)")


def _first_sentences(text: str, n: int = 2) -> str:
    text = _norm(re.sub(r"^\s*WHAT:\s*", "", text or "", flags=re.I))
    if not text:
        return ""
    out = []
    rest = text
    for _ in range(n):
        m = _SENT.match(rest)
        if not m:
            break
        out.append(m.group(1).strip())
        rest = rest[m.end():]
    if not out:
        return text
    return " ".join(out)


def rewrite_from_text(title: str, summary: str = "", body: str = "") -> str | None:
    """A sharper headline taken from the summary or body, or None if nothing usable."""
    for src in (summary, body):
        cand = _first_sentences(src, 1)
        if not cand:
            continue
        if is_caption_title(cand):
            continue
        if len(_words(cand)) < 6:
            continue
        if not _VERB.search(cand):
            continue
        # Tighten a long lead into a headline-length line without inventing words.
        if len(cand) > 160:
            cut = cand[:157].rsplit(" ", 1)[0].rstrip(",;:-— ")
            cand = cut if len(_words(cut)) >= 6 else cand[:160]
        cand = cand.strip()
        if cand and cand.lower() != _norm(title).lower():
            return cand
    return None


def apply(title: str, summary: str = "", body: str = "") -> tuple[str | None, str]:
    """Return (title or None to drop, reason). Good titles come back unchanged."""
    t = (title or "").strip()
    if not t:
        rw = rewrite_from_text(t, summary, body)
        if rw and not is_market_only(rw, summary):
            return rw, "rewrote empty title"
        return None, "empty caption headline"
    if is_market_only(t, summary):
        return None, "market-price move, not a threat event"
    if not is_caption_title(t):
        return t, "ok"
    rw = rewrite_from_text(t, summary, body)
    if rw:
        if is_market_only(rw, summary):
            return None, "caption rewritten to a market-price move"
        return rw, "rewrote caption from summary"
    return None, "caption headline, no usable summary"


def should_hide(title: str, summary: str = "", body: str = "") -> bool:
    """True when this title must not appear on /wire, /map, X, or the newsletter."""
    new, _ = apply(title, summary, body)
    return new is None


def gate(title: str, summary: str = "", body: str = "") -> dict:
    new, reason = apply(title, summary, body)
    if new is None:
        action = "drop"
    elif new != (title or "").strip():
        action = "rewrite"
    else:
        action = "keep"
    return {"action": action, "title": new, "reason": reason}


# ------------------------------------------------------------------ live-pool backfill
def sweep_clusters(conn, now=None):
    """Rewrite or hide live caption titles already in the clusters table.

    Drops set watchlist=2 (hidden; not the crime/obituary agency exception).
    Rewrites update title (and leave category for the display classifier).
    Returns a list of (cluster_id, action, old, new, reason).
    """
    out = []
    try:
        rows = conn.execute(
            "SELECT cluster_id, title, category, brief, watchlist FROM clusters "
            "WHERE watchlist IN (0, 1)"
        ).fetchall()
    except Exception:
        return out
    for row in rows:
        if hasattr(row, "keys"):
            cid, title, cat, brief, wl = row["cluster_id"], row["title"], row["category"], row["brief"], row["watchlist"]
        else:
            cid, title, cat, brief, wl = row[0], row[1], row[2], row[3], row[4]
        new, reason = apply(title or "", brief or "")
        if new is None:
            try:
                conn.execute("UPDATE clusters SET watchlist=2 WHERE cluster_id=?", (cid,))
                out.append((cid, "drop", title, None, reason))
            except Exception:
                continue
        elif new != (title or "").strip():
            try:
                conn.execute("UPDATE clusters SET title=? WHERE cluster_id=?", (new[:300], cid))
                out.append((cid, "rewrite", title, new, reason))
            except Exception:
                continue
    if out:
        try:
            conn.commit()
        except Exception:
            pass
    return out
