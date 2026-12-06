"""High-confidence publish filter for bulk feed items (CD-108, Dec 5 2026; Matt: 100% on-topic, anything unsure does not publish).
Hand-checked Dec 5 2026 on 281 bulk headlines (box dry run, validation titles, first live shard cycle): 244 pass, 0 off-topic among them.
Items that fail are still fetched and counted (bulk watchdog strict_dropped=). Kill: BN_BULK_STRICT=0."""
import re
EN_FN = re.compile(r"\b(the|in|of|after|as|at|on|for|to|from|by|and|with|near|over|is|are|was|were|has|have)\b", re.I)
EVENT = re.compile(r"\b(\d+|two|three|four|five|six|seven|eight|nine|ten|dozens|scores|hundreds|many|several)\b[^.]{0,40}\b(killed|dead|die|died|injured|hurt|wounded|missing|hostages?|kidnapped|rescued|evacuated|displaced|feared dead)\b|"
    r"\b(killed|dies|died|injured|wounded|hurt|kidnapped) (in|after|by|during|when|as|following|near|on|at)\b|"
    r"\b(shot and killed|shot dead|fatal (shooting|stabbing|crash|fire|attack)|drive-by shooting|mass shooting|stabbing (in|at|near|leaves)|"
    r"death toll|kills? \d+|kills? (two|three|four|five|six|seven|eight|nine|ten|dozens)|"
    r"(earthquake|quake) (strikes|hits|shakes|jolts|rocks)|magnitude \d|tornado (warning|emergency|touches|touched|hits|damage)|"
    r"(hurricane|typhoon|cyclone|storm) \w+ (makes landfall|hits|batters|lashes|slams)|wildfires? (spreads?|forces?|burns?|threatens?|rages?)|"
    r"(flood|floods|flooding) (hits?|kills?|swamps?|forces?|halts?|closes?|inundates?|batters?|leaves?|cuts?)|flash flood (warning|emergency)|"
    r"evacuat(e|ed|ion|ions) (order|ordered|of|after|as|in)|explosions? (at|in|on|rocks?|kills?|hits?)|blast (at|in|kills|rocks|hits)|"
    r"(airstrikes?|air strikes?|drone strikes?|missile strikes?|missile attacks?|drone attacks?|shelling) (on|in|kill|hit|target)|"
    r"(cyberattack|cyber attack|ransomware attack) (on|hits|disrupts|cripples|targets)|(hit|struck|targeted) by (a )?(cyberattack|ransomware)|data breach exposes|"
    r"power (outage|outages|cut) (hits|leaves|affects)|without power|"
    r"(outbreak|cases) (spreads?|surges?|rises?|grows?|widens?|tops?|hits?)|(cholera|ebola|measles|bird flu|h5n1|mpox|e\. coli) (outbreak|cases|death)|"
    r"derail(s|ed|ment)|gas leak|oil spill|chemical (leak|spill)|plane crash|helicopter crash|crash kills|bus crash|train crash|"
    r"building collapse|bridge collapse|(fire|blaze) (destroys|kills|guts|rips)|tunnel fire|"
    r"gunmen (kill\w*|attack\w*|abduct\w*|storm\w*)|attack (kills|leaves \d+)|hostage (crisis|taking|situation)|manhunt)\b", re.I)
VETO = re.compile(r"(\?|^\s*(why|how|what|who|when|where|is|are|can|should|inside|opinion|analysis|explainer|watch|video|listen)\b|"
    r"\b(video|watch|photos?|gallery|footage|clip|podcast|anniversary|years? (after|ago|since)|remember\w*|reminder|memorial|tribute|vigil|mourn\w*|honou?r\w*|march(es|ed)? |rally|"
    r"film|movie|series|novel|book|books|game|games|gaming|anime|fans?|album|song|netflix|actor|actress|singer|rapper|celebrity|star|stars|influencer|creators?|"
    r"how to|tips|ways to|guide|best|review|opinion|editorial|column|letters?|explainer|quiz|essay|i write|nightmare|woke|"
    r"shares|stocks?|earnings|ipo|dividend|price target|investors?|lender|"
    r"sport\w*|football|soccer|cricket|rugby|nba|nfl|nhl|mlb|ufc|wwe|boxing|tennis|golf|f1|grand prix|match|league|cup|coach|players?|goals?|season|"
    r"win|wins|won|beat|beats|team|squad|derby|tournament|olympics?|transfer|"
    r"christmas|holiday|santa|charity|fundraiser|awards?|celebrat\w*|festival|concert|parade|"
    r"simulation|drill|exercise|training|mock|hoax|prank|fact.?check|fake|"
    r"recipe|horoscope|crossword|forecast|"
    r"study|studies|research|report says|survey|plan|plans|policy|risk|risks|linked|may|could|would|might|threaten\w*|ready|warns? of|"
    r"sentenc\w*|trial|court|guilty|jury|verdict|prison|appeal|lawsuit|sues?|"
    r"dies at \d+|died at \d+|dead at \d+|obituary|passes away|passed away|funeral|cancer|"
    r"recap|campaign|billboards?|maps?|overhaul|project|relief materials|ad campaign|"
    r"marchers?|mum|silent|in heaven|in brief|world news|news in brief|roundup|round-up|digest|compensation|they (left|warned)|"
    r"cancell?ed|all clear|expired|lifted|"
    r"little information|report about|we|we've|our|us|i|my|you|your|forgotten|truths?|culture|cover-?up|formula|kill zone|"
    r"horses?|cubs?|tiger|wildlife|reserve|zoo|pets?|return(s|ed)? home|averts?|"
    r"demand\w*|justice|protesters|says (mum|mom|dad|father|mother|wife|husband|family)|"
    r"der|die|das|und|zur|zum|mit|nach|bei|von|im|le|la|les|des|du|une|et|los|las|del|para|con|il|della|che|een|het)\b)", re.I)
def strict_v1(title):
    t = (title or "").strip()
    letters = [ch for ch in t if ch.isalpha()]
    if not letters or sum(1 for ch in letters if ch.isascii()) / len(letters) < 0.97: return False
    if len({m.lower() for m in EN_FN.findall(t)}) < 1 or len(re.findall(r"\w+", t)) < 6: return False
    return bool(EVENT.search(t)) and not VETO.search(t)


# ---------------------------------------------------------------- v2 (CD-115, Dec 6 2026, Matt-approved volume plan step 2)
# v1 held ~22% of real incidents (Phase 1 audit, 2 samples) and passed ~12% off-topic (MI6 war-total quotes, a dead shark, dog smuggling).
# v2: no common-word rule (an English EVENT pattern already implies English), more concrete-incident patterns (attacks with a toll,
# shootings, murders, serious-crime arrests, fatal crashes, structure fires, rescues, hazards, outbreaks, cyberattacks on a named victim,
# downed aircraft, official warnings), and narrower vetoes: trailing "- photos/video" credits, "US" and English "die" no longer veto;
# statements, cumulative tallies, aftermath/rehab/mourning, executions, explainers, protests, animal items and minor injuries do.
# Hand-labelled on 400 bulk headlines (tests/fixtures/bulk_strict_labels_20261206.json). Kill switch: BN_BULK_STRICT_V2=0 (back to v1).
import os as _os
_N = r"(\d+|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozens|scores|hundreds|several|many)"
_P = r"(man|woman|men|women|teen|teenager|boy|girl|child|children|kids?|baby|toddler|student|officer|deputy|trooper|constable|police\w*|pilot|driver|motorist|cyclist|bicyclist|pedestrian|worker|workers|miners?|soldiers?|civilians?|person|people|priest|doctor|nurse|guard|journalist|suspect|father|mother|son|daughter|couple|family|resident|hiker|climber|swimmer|surfer|passengers?)"
EVENT2 = re.compile(
    r"\b" + _N + r"\b[^.;:]{0,40}\b(killed|dead|die|died|dies|injured|hurt|wounded|missing|hostages?|kidnapped|abducted|rescued|evacuated|displaced|feared dead|feared trapped|trapped|hospitali[sz]ed)\b|"
    r"\b(killed|dies|died|die|injured|wounded|hurt|kidnapped|abducted|stabbed|shot|trapped) (in|after|by|during|when|as|following|near|on|at|outside|inside)\b|"
    r"\bkill(s|ed|ing)? " + _N + r"\b|\binjur(es|ed|ing) " + _N + r"\b|"
    r"\b(shot and killed|shot dead|shot to death|stabbed to death|beaten to death|hammered to death|burned to death|crushed to death|fatally (shot|stabbed|struck|injured|wounded|hit)|"
    r"fatal (shooting|stabbing|crash|collision|fire|attack|accident|dog attack)|drive-by shooting|mass shooting|school shooting|shooting (at|in|on|near|leaves|kills|injures)|"
    r"stabbing (in|at|near|on|leaves|kills|injures|incident)|open(s|ed)? fire|shoots? (and kills? )?(a |an |two |three )?" + _P + r"|" + _P + r" shot|"
    r"murder(s|ed) (his|her|their|a|an|the) \w+|charged with (murder|manslaughter|homicide|attempted murder)|"
    r"(arrested|charged|held|detained|in custody|arrests?)\b[^.;]{0,60}\b(murder|killing|homicide|manslaughter|shooting|stabbing|rape|kidnapp\w*|abduction|carjacking|armed robbery|hate crime|arson|assault\w*)|"
    r"(murder|killing|homicide|shooting|stabbing|kidnapp\w*|assault)\b[^.;]{0,50}\b(arrested|charged)|"
    r"death toll|feared dead|human remains|bod(y|ies) (found|recovered|pulled)|found dead|"
    r"(earthquake|quake|tremor) (strikes|hits|shakes|jolts|rocks|rattles)|magnitude[- ]\d|"
    r"(tornado|winter storm|blizzard|ice storm|flash flood|flood|hurricane|tropical storm|tsunami|severe thunderstorm|red flag|excessive heat|high wind) (warning|emergency)|"
    r"tornado (touches|touched|hits|damage|rips)|(hurricane|typhoon|cyclone|storm) \w+ (makes landfall|hits|batters|lashes|slams)|"
    r"wildfires? (spreads?|forces?|burns?|threatens?|rages?|destroys?)|(deadly|severe) (floods?|flooding|landslides?|storms?)|"
    r"(flood|floods|flooding|floodwaters?) (hits?|kills?|swamps?|forces?|halts?|closes?|inundates?|batters?|leaves?|cuts?|sweeps?)|"
    r"(landslide|mudslide|debris flow|avalanche|rockslide|bluff collapse|cliff collapse|sinkhole) (kills|buries|hits|leaves|blocks|reported|traps)|"
    r"(volcano|volcanic) \w* ?(erupts|eruption)|erupts?, sending ash|"
    r"evacuat(e|ed|ion|ions) (order|ordered|of|after|as|in)|explosions? (at|in|on|rocks?|kills?|hits?)|blast (at|in|kills|rocks|hits)|"
    r"(airstrikes?|air strikes?|drone strikes?|missile strikes?|missile attacks?|drone attacks?|rocket attacks?|shelling|bombardment|artillery attack) (on|in|kill\w*|hit\w*|target\w*|damage\w*|injur\w*|sets?|spark\w*|caus\w*|overwhelm\w*)|"
    r"attacks? \w+ with \d+ (drones|missiles|rockets)|launch(es|ed)? \d+ (drones|missiles|rockets)|intercepts? \d+ (of \d+ )?(drones|missiles)|"
    r"(attack|attacks|strike|strikes) (kills?|leaves \d+|injur\w*|wounds?)|(tanker|ship|vessel|convoy|base|plant|depot|refinery|hospital|school|mosque|church|temple|synagogue) (attacked|struck|hit|bombed|shelled|targeted)|"
    r"attack(s|ed)? (on|at) (a |an |the )?\w*(convoy|base|mine|plant|depot|hospital|school|mosque|church|temple|synagogue|village|market|camp|police station|checkpoint)|"
    r"(militants?|gunmen|insurgents?|rebels?|terrorists?|jihadists?|bandits?) (kill\w*|attack\w*|abduct\w*|storm\w*|seize\w*|ambush\w*)|"
    r"(troops|forces|soldiers) kill|hostage (crisis|taking|situation|standoff)|taken hostage|standoff|manhunt|"
    r"(cyberattack|cyber attack|cyber-attack|ransomware attack|ransomware|data breach) (on|hits|disrupts|cripples|targets|forces|shuts|takes|exposes)|"
    r"(after|following|hit by|suffers?|confirms?|discloses?|struck by|targeted by) (a |an )?(cyberattack|cyber attack|cyber-attack|ransomware attack|ransomware|data breach)|"
    r"hackers? (breach\w*|hit|steal\w*|stole|leak\w*)|breach(ed|es)? (us|u\.s\.|federal|government|state) |"
    r"power (outage|outages|cut) (hits|leaves|affects)|without power|outages? (hit|across|affect)|"
    r"(outbreak|outbreaks|cases) (spreads?|spread|surges?|rises?|grows?|widens?|tops?|hits?)|(cholera|ebola|measles|bird flu|avian flu|h5n1|mpox|marburg|dengue|e\. coli|listeria|salmonella) (outbreak|outbreaks|cases|death|deaths)|"
    r"(spurious|fake|illicit|toxic|tainted|bootleg|hooch|moonshine) (liquor|alcohol)|"
    r"derail(s|ed|ment)|gas leak|oil spill|chemical (leak|spill|fire)|hazmat|"
    r"(plane|jet|helicopter|chopper|aircraft|f-\d+|fighter jet|drone) (crash|crashes|crashed|shot down|downed|goes down|went down)|(downs|shoots down|shot down) (a |an |the |first )?(us |u\.s\. )?\w* ?(jet|f-\d+|plane|helicopter|drone|aircraft)|"
    r"crash(es)? (kills?|leaves|claims|injures?)|killed in (a |an )?(crash|collision|accident|road accident)|(bus|train|car|truck|road|head-on|motorcycle|multi-vehicle) (crash|collision|accident)|"
    r"dies? (from|of) injuries|hit-and-run|car plunges|plunges? (from|off|into)|vehicle crashes into|crashes into (a |an |the )?(restaurant|store|shop|home|house|building|crowd|cruiser)|"
    r"building collapse|bridge collapse|collapses?,? (leaving|kills|killing|trapping)|(market|building|bridge|roof|wall|mine|tunnel) collapses|"
    r"(fire|blaze) (destroys|kills|guts|rips|engulfs|damages|breaks out|tears|displaces)|(house|home|apartment|building|structure|restaurant|flat|warehouse|factory|plant|hotel|tunnel|mosque|church|school|store|truck) (fire|blaze)|arson|arsonists?|set fire to|"
    r"shark attack|crocodile attack\w*|alligator attack\w*|bear attack|dog attack|mauled|killed by (two |a |three )?(family )?dogs|attack by (family )?dogs|"
    r"drown(s|ed|ing)|swept away|slip into|missing (after|in|at) .{0,30}(river|sea|lake|beach|flood)|search (continues|underway|launched|resumes) for (missing|survivors|victims)|"
    r"(riots?|clashes|unrest) (kill\w*|leave \d+|erupt\w*)|riots? over|"
    r"rescue\w* (injured |stranded |trapped |missing )?(hiker|climber|swimmer|surfer|crew|workers|miners|survivors|residents|children|passengers|people|motorists)|"
    r"(life-threatening|critical|serious) (injuries|condition)|in critical condition|"
    r"(police|sheriff's|state) (officer|deputy|deputies|chief|constable|trooper|troopers)s? (shot|killed|injured|wounded|stabbed)|"
    r"says it (killed|targeted|struck|shot down)|(drone|missile|air|russian|israeli|ukrainian|rocket) strikes? (on|hit\w*|kill\w*|injur\w*|damag\w*|target\w*)|"
    r"bomb attack|bombing|car bomb|suicide bomb\w*|(detain\w*|arrest\w*)\b[^.;]{0,40}\bover\b[^.;]{0,30}\bdeath|hackers?\b[^.;]{0,30}\bbreach\w*|"
    r"\b(plane|helicopter|chopper|aircraft|jet)\b[^.;]{0,40}\bcrash(ed|es)|"
    r"(drones?|missiles?|rockets?|russians?|russia|forces|troops) (attack|attacks|strike|strikes|hit|hits|pound|pounds)\b[^.;]{0,40}\b(plant|base|infrastructure|vehicle|city|region|oblast|village|town|port|facility|depot|refinery|airfield|grid|equipment|building)|"
    r"attack (damages|destroys)|causing power outages|attack\w* (\w+ )?convoy|fire on \d+\w* floor|(chip pan|kitchen|flat) fire|"
    r"\d(\.\d)?-magnitude|earthquakes?,? (and )?(aftershocks )?(rattle|strike|hit|shake|jolt|rock)\w*|"
    r"kidnapp(ed|ing)|abduct(ed|ion)|carjack\w*)\b", re.I)
VETO2 = re.compile(r"(\?|^\s*(why|how|what|who|when|where|is|are|can|should|inside|opinion|analysis|explainer|watch|video|videos|photos?|listen|in pictures|explained)\b|"
    r"\b(watch:|video:|photos:|gallery|podcast|anniversary|years? (after|ago|since)|remember\w*|reminder|memorial|tribute|vigil|mourn\w*|honou?r\w*|laid to rest|funeral|marchers?|march(es|ed)? (in|across|through|to|after)|rally|"
    r"film|movie|series|novel|book|books|game|games|gaming|anime|fans?|album|song|netflix|actor|actress|singer|rapper|celebrity|star|stars|influencer|creators?|tier list|"
    r"how to|tips|ways to|guide|best|review|opinion|editorial|column|letters?|explainer|explained|what we know|what it means|takeaways|timeline|live updates|quiz|essay|i write|nightmare|woke|"
    r"shares|stocks?|earnings|ipo|dividend|price target|investors?|lender|etf|"
    r"sport\w*|football|soccer|cricket|rugby|nba|nfl|nhl|mlb|ufc|wwe|boxing|tennis|golf|f1|grand prix|match|league|cup|coach|players?|goals?|season|injury report|injury news|predicted xis|kickoff|"
    r"win|wins|won|beat|beats|team|squad|derby|tournament|olympics?|transfer|"
    r"christmas|holiday|santa|charity|fundraiser|awards?|celebrat\w*|festival|concert|parade|"
    r"simulation|drill|exercise|training|mock|hoax|prank|fact.?check|fake news|"
    r"recipe|horoscope|crossword|forecast|"
    r"study|studies|research|report says|survey|plan|plans|policy|risk|risks|linked|may|could|would|might|threaten\w*|ready|warns? of|vows?|urges?|condemn\w*|calls? (on|for)|"
    r"sentenc\w*|trial|court|guilty|jury|verdict|prison|appeal|lawsuit|sues?|bail|jail term|execut(ed|es|ion)|firing squad|death row|death sentence|clemency|"
    r"dies at \d+|died at \d+|dead at \d+|obituary|death notice|passes away|passed away|cancer|"
    r"recap|campaign|billboards?|maps?|overhaul|project|relief materials|ad campaign|"
    r"silent|in heaven|in brief|world news|news in brief|roundup|round-up|digest|morning brief|compensation|they (left|warned)|"
    r"cancell?ed|all clear|expired|lifted|"
    r"little information|report about|we|we've|our|i|my|you|your|forgotten|truths?|culture|cover-?up|formula|kill zone|"
    r"horses?|cubs?|tiger|wildlife|reserve|zoo|pets?|cats?|kittens?|puppies|whales?|dolphins?|seals?|turtles?|return(s|ed)? home|averts?|smuggl\w*|"
    r"demand\w*|justice|protest\w*|says (mum|mom|dad|father|mother|wife|husband|family)|"
    r"(chief|minister|president|spokes\w*|official|ministry|general staff|analyst|expert|intelligence)s? (says|said|claims?|estimates?)|"
    r"(more than|over|nearly|almost|about) \d{1,3},\d{3}|since (the )?(war|start|beginning|january|verdict)|so far this|this year|(in|over|during|since) (the )?(last|past) (week|month|year)|per day|a day in|"
    r"analysis|aqi|air quality|pollution|chargesheets?|charge ?sheet|helpline|drowning in their|charges dropped|names? (man|woman|victim)|id (man|woman|victim)|dies natalis|\d+-sided|top \d+|top-rated|law firms?|attorneys?|lawyers? for|drowning in a|has ended|have ended|expired|reopens?|reopened|blood drives?|gives? (an )?update|update on|this week|week in review|a year on|years on|year after|gather|thanks?|thanked|thanking|(dies|died|death) in .{0,25}(jail|prison|custody)|refused .{0,20}money|crackdown|excise|backtracks?|tombs?|archaeolog\w*|pre-hispanic|crib|inmate|in jail|in prison|in custody death|investigators say|family dog|pet|nasty encounter|faces fresh|percent|report says|says report|shot in the arm|dies at (\d+|[a-z]+-[a-z]+|ninety|eighty|seventy|sixty|hundred)|bare-knuckle|bout|standoff over|locked in|interviews?|recounts?|rallies|community rall\w*|over (the )?past|so far this|official death toll|summer floods|possible|forecast|probes?|domestic dispute|administrative leave|will not face|no charges|turns? (himself|herself) in|involvement|house of horrors|unsafe conditions|reward|keeper|tigress|(dog|cat|horse|puppy|kitten|cattle)s? (trapped|rescued|stuck)|rescues? (a |the )?(dog|cat|horse|puppy|kitten)|der|und|für|nicht|mit|wie|auf|ist|das|eine?|tributes?|identified|war of words|row over|spat|famil(y|ies) says?|her family|his family|recurring|cost of|marks? the|died of|eating disorder|malnutrition|warns?|establish\w*|help return|have returned|returned to|speaks|exclusive\w*|in (19\d\d|20[01]\d|202[0-5])|archive|data shows|new data|figures show|statistics|licen[cs]e|neglect|a video|glimpse|offers|"
    r"(rhino|rhinos|elephants?|dogs?|cows?|cattle|birds?|deer|bears?|monkeys?|leopards?|lions?) (found dead|dies|died|killed|dead)|rhino|elephant|claims? that|plotted|allegations?|alleges|reveal\w*|takes \w+ turn|turn as|: report$|humiliat\w*|stable condition|group says|shark (found|washes|spotted)|"
    r"rehabilitation|recovering|recovery|continues? (rehab|recovery)|minor injur\w*|friendly fire|probe|investigat\w* (as|whether)|"
    r"paddy|crops?|saves?|"
    r"der|das|und|zur|zum|mit|nach|bei|von|im|le|la|les|des|du|une|et|los|las|del|para|con|il|della|che|een|het|na|em|og|av|og)\b)", re.I)

def strict_v2(title):
    t = (title or "").strip()
    letters = [ch for ch in t if ch.isalpha()]
    if not letters or sum(1 for ch in letters if ch.isascii()) / len(letters) < 0.97: return False
    if len(re.findall(r"\w+", t)) < 5: return False
    if re.search("[\u201e\u00e4\u00f6\u00fc\u00df\u00e9\u00e8\u00f1\u00e7\u00e3]", t): return False   # German/French/Spanish/Portuguese text that is "mostly ASCII"
    return bool(EVENT2.search(t)) and not VETO2.search(t)

def strict(title):
    if _os.environ.get("BN_BULK_STRICT_V2", "1") == "0":
        return strict_v1(title)
    return strict_v2(title)
