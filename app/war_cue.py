"""Shared War & conflict cues (Matt t127u).

Military / war language always outranks Crime in classification and hashtags.
A civilian crime story must not be tagged #Crime / #Assault / #TrueCrime when the
actors are Russian forces, troops, missiles, or the like.
"""
from __future__ import annotations
import re

# National or armed forces, weapons, and classic conflict vocabulary.
# "drone" is kept (existing hub behavior) so "Russian drone targets rescuers" stays war.
_WAR_RX = re.compile(
    r"(?:"
    r"\b(?:russian|ukrainian|israeli|iranian|syrian|north korean|korean|nato|"
    r"houthi|houthis|hamas|hezbollah|idf|rebel|militia|government|military|allied|"
    r"occupying|enemy|federal)\s+forces\b|"
    r"\bforces\s+(?:attack|strike|shell|bombard|storm|advance|clash|open fire)|"
    r"\b(?:troops|military|airstrikes?|air[- ]strikes?|artillery|shelling|bombardment|"
    r"frontlines?|front[- ]lines?|invasion|ceasefire|warships?|fighter jets?|"
    r"missiles?|drone strikes?|drones?|army|navy|naval|insurgen\w*|militants?|"
    r"hezbollah|hamas|houthis?|\bidf\b|blockade|boat strike|jihad|rebels?|"
    r"warplanes?|ground assault|bombard)\b|"
    r"\bwar\b"
    r")",
    re.I,
)

# "police forces attack protesters" is unrest/crime, not war, unless other military cues remain.
_CIVIL_FORCE = re.compile(r"\b(?:police|security|border|law enforcement)\s+forces\b", re.I)

# Tags that are tone-deaf or wrong on a war story, and entertainment/podcast flavor
# that must never appear on this emergency wire.
CRIME_TAGS = {"crime", "truecrime", "assault", "robbery", "burglary", "theft",
              "homicide", "murder", "manhunt", "arrest", "charges", "police"}
BANNED_TAGS = {
    "truecrime", "truecrimepodcast", "crimejunkie", "dateline", "podcast",
    "clickbait", "gossip", "viral", "drama", "tea", "shocking", "unbelievable",
    "watchthis", "mustwatch", "breakingbad", "crimewatch",
} | CRIME_TAGS  # CRIME_TAGS are banned only on war stories; TrueCrime is always banned


ALWAYS_BAN = {
    "truecrime", "truecrimepodcast", "crimejunkie", "dateline", "podcast",
    "clickbait", "gossip", "viral", "drama", "tea", "shocking", "unbelievable",
    "watchthis", "mustwatch", "breakingbad", "crimewatch",
}


def is_war(text: str) -> bool:
    """True when the headline/summary is about armed conflict or military action."""
    t = text or ""
    t = _CIVIL_FORCE.sub(" ", t)
    return bool(_WAR_RX.search(t))


def drop_crime_tags(tags):
    """Remove crime-beat tags from a war story's hashtag list (order preserved)."""
    out = []
    seen = set()
    for t in tags or []:
        s = (t or "").lstrip("#")
        if not s:
            continue
        if s.lower() in CRIME_TAGS or s.lower() in ALWAYS_BAN:
            continue
        k = s.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
    return out
