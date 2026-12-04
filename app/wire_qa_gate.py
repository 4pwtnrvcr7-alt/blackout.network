"""Wire QA gate (Dec 3 2026, Matt t442u "QA checks are failing"): non-threat entertainment / gaming rejection, keyword-collision
guards and summary boilerplate stripping. Pure functions, no network, no database, no state.

Live failures this closes (four screenshots):
  * "Woman asked gamers to kill her husband's World of Warcraft character so he would go to bed"  -> was CRIME   (the word "kill")
  * "Roblox partners with Epidemic Sound to bring royalty-free music to games ..."               -> was HEALTH   (the brand "Epidemic")
  * "PS5 games in December: Rayman, Attack on Titan 3 and Path of Exile 2"                       -> was WAR      (the title "Attack")
  * "Another body recovered from Lady Bird Lake as October death remains unresolved"             -> was #WorldAffairs (no crime cue)
  * summaries ending "(Picture: AFP/Getty Images)" or "... Continued Source"

entertainment_reason(title, summary="") -> reason string, or None when the story may be on the Wire / Map.
    Video games, consoles, in-game characters, game / music licensing, esports, movies, TV, anime, awards shows, celebrity gossip and
    sports scores are not threat news. A genuine real-world threat in the same headline (data breach, ransomware, shooting, arrest,
    child-safety crime, outage ...) always wins, so "Roblox hit by data breach" or "Fortnite player swatted" still publish.
neutralize(text) -> text with brand / title collisions ("Epidemic Sound", "Attack on Titan", "kill ... character") defused, so the
    category classifiers never read them as disease, war or crime.
strip_boilerplate(text) -> summary without "(Picture: ...)", "(Photo: ...)", "(Image: ...)", "... Continued Source", trailing "Source".
Kill switch: BN_WIRE_ENTERTAINMENT=0 (the gate only; neutralize and strip stay on).
"""
import os, re


def on():
    return os.environ.get("BN_WIRE_ENTERTAINMENT", "1") != "0"


# ------------------------------------------------------------------ collisions: names that contain a threat word
_COLLISIONS = re.compile(
    r"\bEpidemic\s+Sound\b|\bAttack\s+on\s+Titan\b|\bShingeki\s+no\s+Kyojin\b|\bAttaque\s+des\s+Titans\b|\bAtaque\s+a\s+los\s+Titanes\b|"
    r"\bPath\s+of\s+Exile\b|\bCall\s+of\s+Duty\b|\bGrand\s+Theft\s+Auto\b|\bCounter-?Strike\b|\bGhost\s+Recon\b|\bSniper\s+Elite\b|"
    r"\bFar\s+Cry\b|\bDying\s+Light\b|\bDead\s+Space\b|\bDead\s+by\s+Daylight\b|\bResident\s+Evil\b|\bSilent\s+Hill\b|\bMortal\s+Kombat\b|"
    r"\bGears\s+of\s+War\b|\bWar\s+Thunder\b|\bWorld\s+of\s+Tanks\b|\bWorld\s+of\s+Warships\b|\bTotal\s+War\b|\bBattlefield\b|"
    r"\bPlague\s+(?:Inc|Tale)\b|\bOutbreak\s+(?:Z|Zombie)\b|\bThe\s+Last\s+of\s+Us\b|\bWalking\s+Dead\b|\bKill\s+Bill\b", re.I)
# "kill her husband's World of Warcraft character", "killed my avatar", "kill the boss in Elden Ring"
_KILL_FICTION = re.compile(
    r"\bkill(?:s|ed|ing)?\b[^.;:!?]{0,60}\b(?:characters?|avatars?|in-?game|online (?:character|avatar)|gameplay|boss(?:es)?|raid|mobs?|npcs?|players?'?\s+(?:character|avatar))\b",
    re.I)


def neutralize(text):
    """Defuse brand / title collisions and in-game 'kill' phrases for the category classifiers (display and routing only)."""
    t = str(text or "")
    t = _COLLISIONS.sub(" ", t)          # removed outright: "Epidemic Sound" must leave no "epidemic" substring for a loose classifier regex
    t = _KILL_FICTION.sub(" ", t)
    return " ".join(t.split())


# ------------------------------------------------------------------ entertainment / gaming
_GAMING = re.compile(
    r"\b(?:world\s+of\s+warcraft|warcraft|roblox|fortnite|minecraft|playstation|ps[2-6]|xbox|nintendo|switch\s*2|steam\s+(?:deck|sale|store|page|release|game|games)|on\s+steam|"
    r"ubisoft|rayman|attack\s+on\s+titan|path\s+of\s+exile|elden\s+ring|baldur'?s\s+gate|valorant|league\s+of\s+legends|genshin|"
    r"call\s+of\s+duty|grand\s+theft\s+auto|gta\s*(?:v|vi|6|5)?|zelda|pok[eé]mon|sonic\s+the|halo\s+infinite|cyberpunk\s+2077|apex\s+legends|"
    r"epic\s+games|riot\s+games|electronic\s+arts|activision|square\s+enix|capcom|bandai\s+namco|gamescom|"
    r"video\s*games?|videogames?|videojuegos?|jeux\s+vid[eé]o|videospiel\w*|juegos\s+de\s+\w+|games?\s+(?:review|release|launch|trailer|pass|developer|studio|publisher)|"
    r"in-?game|gamers?|gaming|gameplay|esports?|e-sports?|dlc|game\s+consoles?|consoles?\s+(?:game|release|launch|bundle)|creator\s+store|"
    r"royalty-?free\s+music|music\s+licensing|epidemic\s+sound|twitch\s+streamer|speedrun\w*|loot\s+box(?:es)?)\b", re.I)
_SCREEN = re.compile(
    r"\b(?:box\s+office|movie\s+(?:trailer|review|premiere|sequel|release)|(?:film|game|official)\s+trailer|film\s+(?:festival|review|premiere|sequel)|netflix\s+(?:series|show|doc\w*)|tv\s+(?:series|show)|season\s+(?:finale|premiere|\d+)|"
    r"streaming\s+(?:series|show)|sitcom|reality\s+(?:tv|show)|love\s+island|the\s+bachelor|anime|manga|k-?pop|grammys?|oscars|academy\s+awards|emmys|golden\s+globes?|bafta|"
    r"met\s+gala|red\s+carpet|celebrity|celebrities|gossip|kardashian|album\s+(?:release|drop)|new\s+single|world\s+tour|spotify\s+wrapped|"
    r"fan\s+theor\w+|cosplay|comic-?con|dc\s+comics|star\s+wars|disney\+)\b", re.I)
_SPORT = re.compile(
    r"\b(?:\d{1,3}\s*[-\u2013]\s*\d{1,3}\s+(?:win|victory|defeat|loss|draw|rout|thriller)|(?:beat|beats|edge|edges|defeat|defeats|top|tops|rout|routs)\s+[A-Z][\w.]+\s+\d{1,3}\s*[-\u2013]\s*\d{1,3}|"
    r"nfl\s+(?:week|draft|odds|picks)|nba\s+(?:finals|odds|picks|trade)|mlb\s+(?:trade|free\s+agen\w+|draft)|premier\s+league\s+(?:table|fixtures?|preview|recap)|"
    r"fantasy\s+(?:football|baseball|basketball)|transfer\s+(?:window|rumou?rs?)|match\s+(?:report|preview)|final\s+score|post-?game|pre-?game)\b", re.I)

# A real-world threat in the SAME headline wins: these are never mere entertainment.
_REAL = re.compile(
    r"\b(?:data\s+breach\w*|breached|ransomware|cyber-?attacks?|hacked|hackers?|malware|phishing|outage|outages|down\s+for\s+(?:hours|users)|"
    r"shooting|shot\s+(?:dead|and\s+killed)|gunman|stabb\w*|murder\w*|homicide|manslaughter|bomb\s+threat|bomb|explosion|evacuat\w*|"
    r"arrested|arrest|charged\s+with|indicted|sentenced|convicted|police\s+(?:say|said|investigat\w*)|"
    r"child\s+(?:abuse|exploitation|safety|predators?|grooming)|groomers?|grooming|predators?|swat(?:ting|ted)|extremis\w*|terror\w*|hostage|kidnap\w*|"
    r"killed|slain|fatal\w*|dies\s+(?:in|after)|died\s+(?:in|after)|injur\w*|earthquake|wildfire|tornado|hurricane|flood\w*|fraud|scam\w*|lawsuit\s+alleg\w*|sex\s+trafficking|stampede|crash\s+(?:kill|injur)\w*)\b", re.I)


import functools


@functools.lru_cache(maxsize=40000)
def _pr_reason(head, summary):
    """press_release.reason on a headline (+ summary start), memoised: the Wire pool filter runs this for every item on every request."""
    import press_release as _PR
    return _PR.reason(head, summary)


def entertainment_reason(title, summary=""):
    """Reason string when the story is games / music licensing / film / TV / celebrity / sports scores with no real-world threat, else None."""
    if not on():
        return None
    head = " ".join(str(title or "").split())
    if not head:
        return None
    try:   # Dec 4 2026 (Matt t527u/t528u): press releases and promo / advice copy are not threat news (map, x7 and x poster call this)
        pr = _pr_reason(head, " ".join(str(summary or "").split())[:240])
        if pr:
            return "non-threat " + pr
    except Exception:
        pass
    t = neutralize_for_gate(head)
    hit = _GAMING.search(head) or _GAMING.search(t) or _KILL_FICTION.search(head)
    kind = "gaming"
    if not hit:
        hit = _SCREEN.search(head); kind = "entertainment"
    if not hit:
        hit = _SPORT.search(head); kind = "sports score"
    if not hit:
        return None
    # real threat words are checked on the headline with collisions and in-game kill phrases removed
    if _REAL.search(t):
        return None
    return "non-threat " + kind


def neutralize_for_gate(head):
    """Headline for the real-threat check: collision names and in-game 'kill ... character' phrases removed entirely."""
    return neutralize(head)


def blocked(title, summary=""):
    return bool(entertainment_reason(title, summary))


# ------------------------------------------------------------------ summary boilerplate
_CREDIT = re.compile(r"[\(\[]\s*(?:picture|pictures|photo|photos|photograph|image|images|pic|credit|image\s+credit|photo\s+credit|photo\s+by|picture\s+by|getty|afp|reuters|ap)\s*[:/\u2013-][^\)\]]{0,120}[\)\]]", re.I)
_CONTINUED = re.compile(r"\s*(?:\u2026|\.{3})?\s*(?:continued\s+source|continue\s+reading(?:\s+source)?|read\s+more\s+source)\b\s*[.\u2026]*\s*$", re.I)
_TRAIL_SRC = re.compile(r"(\u2026|\.{3})\s*source\s*$", re.I)
_TRAIL_CONT = re.compile(r"\s*(?:\u2026|\.{3})\s*continued\s*$", re.I)


def strip_boilerplate(text):
    """Drop scraping artifacts from a story summary / dek; returns the text otherwise unchanged (whitespace collapsed)."""
    s = str(text or "")
    if not s:
        return s
    s = _CREDIT.sub(" ", s)
    for _ in range(2):
        s = _CONTINUED.sub("\u2026", s) if _CONTINUED.search(s) else s
        s = _TRAIL_SRC.sub(r"\1", s)
        s = _TRAIL_CONT.sub("\u2026", s)
    s = " ".join(s.split())
    s = re.sub(r"\s+([,.;:!?\u2026])", r"\1", s)
    return s
