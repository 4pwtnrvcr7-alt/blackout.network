"""Multilingual threat/incident keyword classifier for the bulk fetcher (CD-108, 2026-12-05).

Cheap on the $7 worker: precompiled regexes, no model download. Covers es, pt, fr, de, it, nl, pl, cs, ro, ru/uk, tr, ar, fa, he,
id/ms, vi, tl, sw, hi, bn, zh, ja, ko, th, el, sv/no/da, fi, hu. Returns a scanner category or None.
Two rails: (1) a NOISE list per language (sport, recipes, entertainment) vetoes; (2) the headline must match an incident word,
not just a topic word. English titles keep using scanner.classify + the bulk THREAT regex; this only runs when that says 'other'.
"""
import re

# Latin-script words use a leading word boundary (prefix match keeps inflections). Non-Latin scripts match as substrings.
_L = {
 "war/conflict": [
  # es/pt/it/fr
  "ataque", "bombarde", "misil", "míssil", "missil", "dron", "drone", "guerra", "tropas", "ejército", "exército", "militar", "explosi", "explosão",
  "tiroteo", "tiroteio", "disparos", "muert", "mortos", "morto", "asesinad", "assassinad", "heridos", "feridos", "rehén", "refém", "secuestr", "sequestr",
  "attaque", "attentat", "frappe", "missile", "guerre", "soldats", "armée", "tués", "blessés", "fusillade", "otage", "terroris",
  "attacco", "bombardament", "esercito", "uccis", "feriti", "sparatoria", "ostaggi", "attentato",
  # de/nl/nordic
  "angriff", "anschlag", "rakete", "krieg", "soldaten", "getötet", "tote ", "verletzt", "schüsse", "explosion", "geisel",
  "aanval", "aanslag", "oorlog", "doden", "gewonden", "schietpartij", "gijzel",
  "angrep", "anfall", "kriget", "krigen", "dödade", "drept", "skottlossning", "eksplosion",
  # pl/cs/ro/hu/fi/el(latin none)/tr/id/vi/tl/sw
  "atak", "ostrzał", "rakiet", "wojn", "zabit", "rann", "strzelanin", "wybuch",
  "útok", "válk", "zabit", "zraněn", "střelb", "výbuch",
  "atac", "război", "rachet", "uciși", "răniți", "explozi", "împușc",
  "támadás", "háború", "rakéta", "meghalt", "sebesült", "robbanás", "lövöldözés",
  "hyökkäys", "sota", "ohjus", "kuoli", "haavoittui", "räjähdys", "ammuskelu",
  "saldırı", "savaş", "füze", "öldü", "yaralı", "patlama", "silahlı", "terör", "rehine",
  "serangan", "perang", "rudal", "tewas", "luka-luka", "ledakan", "penembakan", "teroris", "sandera",
  "tấn công", "chiến tranh", "tên lửa", "thiệt mạng", "bị thương", "vụ nổ", "nổ súng",
  "pag-atake", "digmaan", "patay", "sugatan", "pagsabog", "pamamaril",
  "shambulio", "vita", "waliuawa", "kujeruhiwa", "mlipuko", "risasi",
 ],
 "natural disaster": [
  "terremoto", "sismo", "temblor", "inundaci", "enchente", "inundaç", "alluvione", "huracán", "furacão", "tormenta", "tempestade", "incendio forestal",
  "incêndio florestal", "deslizamiento", "deslizamento", "tsunami", "volcán", "vulcão", "vulcano", "erupci", "erupç", "tornado", "ciclón", "ciclone", "sequía",
  "séisme", "tremblement de terre", "inondation", "crue", "ouragan", "tempête", "incendie", "glissement de terrain", "volcan", "éruption", "canicule",
  "erdbeben", "hochwasser", "überschwemmung", "sturm", "orkan", "waldbrand", "unwetter", "lawine", "erdrutsch", "vulkan",
  "aardbeving", "overstroming", "storm", "bosbrand", "noodweer",
  "trzęsienie ziemi", "powódź", "huragan", "pożar", "zemětřesení", "povodn", "požár", "cutremur", "inundați", "furtun", "incendiu",
  "földrengés", "árvíz", "vihar", "erdőtűz", "maanjäristys", "tulva", "myrsky", "metsäpalo",
  "deprem", "sel ", "fırtına", "orman yangını", "heyelan", "yanardağ",
  "gempa", "banjir", "longsor", "tanah longsor", "topan", "kebakaran hutan", "erupsi", "gunung api",
  "động đất", "lũ lụt", "bão", "sạt lở", "cháy rừng", "lindol", "baha", "bagyo", "pagguho", "tetemeko", "mafuriko", "kimbunga",
 ],
 "disease": [
  "brote", "surto", "epidemia", "pandemia", "virus", "vírus", "dengue", "cólera", "colera", "sarampión", "sarampo", "gripe aviar", "ébola",
  "épidémie", "rougeole", "grippe aviaire", "choléra", "variole", "ausbruch", "seuche", "masern", "vogelgrippe", "uitbraak", "mazelen", "vogelgriep",
  "epidemi", "salgın", "kızamık", "wabah", "campak", "flu burung", "dịch bệnh", "sởi", "cúm gia cầm", "mlipuko wa", "kipindupindu", "odra", "ognisko",
 ],
 "political": [
  "golpe de estado", "estado de emergencia", "estado de emergência", "protesta", "protesto", "manifestaci", "disturbios", "toque de queda", "sanciones",
  "coup d'état", "état d'urgence", "manifestation", "émeute", "couvre-feu", "sanctions", "putsch", "ausnahmezustand", "proteste", "krawall", "ausgangssperre",
  "noodtoestand", "rellen", "darbe", "olağanüstü hal", "protesto", "kudeta", "unjuk rasa", "kerusuhan", "jam malam", "đảo chính", "biểu tình", "bạo loạn",
  "zamach stanu", "stan wyjątkowy", "zamieszki", "stare de urgență", "proteste", "kudeta",
 ],
 "cyber": [
  "ciberataque", "ataque informático", "hackeo", "hackers", "filtración de datos", "vazamento de dados", "cyberattaque", "piratage", "fuite de données",
  "cyberangriff", "hackerangriff", "datenleck", "cyberaanval", "datalek", "siber saldırı", "veri sızıntısı", "serangan siber", "kebocoran data",
  "tấn công mạng", "rò rỉ dữ liệu", "cyberatak", "wyciek danych", "kybernetick",
 ],
 "crime": [
  "asesinato", "homicidio", "homicídio", "apuñal", "esfaquead", "detenido", "preso ", "policía", "polícia", "polizia", "meurtre", "poignard", "interpellé",
  "mord", "messerangriff", "festgenommen", "polizei", "moord", "steekpartij", "politie", "aangehouden", "cinayet", "bıçak", "gözaltı", "pembunuhan",
  "penikaman", "ditangkap", "polisi", "giết người", "đâm", "bắt giữ", "morderstwo", "zatrzyman", "policj", "vražd", "policie", "crimă", "poliți",
 ],
}
_N = {  # non-Latin scripts: substring match
 "war/conflict": ["обстрел", "ракет", "атака", "удар по", "беспилот", "дрон", "войн", "погиб", "убит", "ранен", "взрыв", "стрельб", "теракт", "заложник",
                  "обстріл", "атак", "загинул", "поранен", "вибух", "війн",
                  "قصف", "صاروخ", "غارة", "هجوم", "مسيرة", "حرب", "قتلى", "قتيل", "جرحى", "انفجار", "إطلاق نار", "رهائن",
                  "حمله", "موشک", "پهپاد", "جنگ", "کشته", "زخمی", "انفجار", "תקיפה", "טיל", "מלחמה", "הרוגים", "פצועים", "פיצוץ", "ירי",
                  "空袭", "导弹", "无人机", "袭击", "战争", "死亡", "遇难", "受伤", "爆炸", "枪击", "空襲", "攻撃", "ミサイル", "戦争", "死亡", "負傷", "爆発", "銃撃",
                  "공습", "미사일", "드론", "공격", "전쟁", "사망", "부상", "폭발", "총격", "हमला", "मिसाइल", "युद्ध", "मौत", "मारे गए", "घायल", "विस्फोट", "गोलीबारी",
                  "হামলা", "যুদ্ধ", "নিহত", "আহত", "বিস্ফোরণ", "โจมตี", "ขีปนาวุธ", "สงคราม", "เสียชีวิต", "บาดเจ็บ", "ระเบิด", "ยิง",
                  "επίθεση", "πύραυλ", "πόλεμ", "νεκρ", "τραυματ", "έκρηξη", "πυροβολισμ"],
 "natural disaster": ["землетрясен", "наводнен", "ураган", "шторм", "лесной пожар", "извержен", "цунами", "оползень", "землетрус", "повінь",
                      "زلزال", "فيضان", "إعصار", "عاصفة", "حرائق", "تسونامي", "زلزله", "سیل", "طوفان", "רעידת אדמה", "שיטפון", "סערה",
                      "地震", "洪水", "台风", "暴雨", "山火", "海啸", "火山", "泥石流", "台風", "大雨", "津波", "噴火", "土砂", "지진", "홍수", "태풍", "산불", "쓰나미",
                      "भूकंप", "बाढ़", "चक्रवात", "तूफान", "भूस्खलन", "ভূমিকম্প", "বন্যা", "ঘূর্ণিঝড়", "แผ่นดินไหว", "น้ำท่วม", "พายุ", "ไฟป่า",
                      "σεισμ", "πλημμύρ", "καταιγίδ", "πυρκαγι"],
 "disease": ["вспышк", "эпидеми", "вирус", "холер", "корь", "птичий грипп", "تفشي", "وباء", "فيروس", "كوليرا", "حصبة", "疫情", "病毒", "爆发", "霍乱", "麻疹", "禽流感",
             "感染拡大", "ウイルス", "鳥インフル", "麻しん", "감염", "바이러스", "홍역", "조류독감", "प्रकोप", "महामारी", "वायरस", "हैजा", "खसरा", "การระบาด", "ไวรัส", "επιδημί"],
 "political": ["переворот", "чрезвычайное положение", "протест", "беспорядк", "комендантский час", "санкци", "انقلاب", "حالة الطوارئ", "احتجاج", "مظاهر", "حظر تجول", "عقوبات",
               "政变", "紧急状态", "抗议", "骚乱", "宵禁", "制裁", "クーデター", "非常事態", "抗議", "暴動", "쿠데타", "비상사태", "시위", "폭동", "तख्तापलट", "आपातकाल", "विरोध प्रदर्शन",
               "รัฐประหาร", "ภาวะฉุกเฉิน", "ประท้วง", "πραξικόπημα", "διαδήλωσ"],
 "cyber": ["кибератак", "хакер", "утечка данных", "هجوم إلكتروني", "اختراق", "网络攻击", "黑客", "数据泄露", "サイバー攻撃", "ハッカー", "情報漏えい", "사이버 공격", "해킹", "개인정보 유출",
           "साइबर हमला", "हैकर"],
 "crime": ["убийств", "задержан", "полици", "нападени с нож", "جريمة قتل", "طعن", "اعتقال", "الشرطة", "谋杀", "凶杀", "持刀", "警方", "逮捕", "殺人", "刺傷", "警察", "容疑者",
           "살인", "흉기", "경찰", "체포", "हत्या", "चाकू", "गिरफ्तार", "पुलिस", "ฆาตกรรม", "ตำรวจ", "จับกุม", "δολοφον", "αστυνομ"],
}
NOISE = re.compile(r"(?i)\b(fútbol|futebol|football|fußball|calcio|voetbal|piłk|futbol|liga|champions|partido|jogo|match|gol |receta|receita|recette|rezept|ricetta|"
                   r"recept|película|filme|film |série|serie |novela|concierto|concert|konzert|horóscopo|horoscope|horoskop|moda|mode |celebridad|famos|"
                   r"juego|jogo|spiel|gioco|game|videojuego|tenis|tennis|baloncesto|basquete|basket|olimp|torneo|torneio|tournoi|turnier)"
                   r"|футбол|матч|рецепт|фильм|сериал|كرة القدم|مباراة|وصفة|فيلم|足球|比赛|电影|电视剧|食谱|サッカー|試合|映画|ドラマ|レシピ|축구|경기|영화|드라마|레시피|"
                   r"फुटबॉल|क्रिकेट|मैच|फिल्म|ฟุตบอล|ภาพยนตร์")

def _compile(words, latin):
    if latin: return re.compile(r"(?i)(?<![\w])(" + "|".join(re.escape(w.strip()) for w in words) + ")")
    return re.compile("(" + "|".join(re.escape(w) for w in words) + ")")
_RX = [(cat, _compile(_L.get(cat, []), True) if _L.get(cat) else None, _compile(_N.get(cat, []), False) if _N.get(cat) else None)
       for cat in ("natural disaster", "disease", "cyber", "political", "war/conflict")]   # "crime" words kept for a later pass (scanner has no crime category)   # specific first, broad conflict last

def classify(title, desc=""):
    """Category for a non-English headline, or None. Title must carry the incident word (desc only breaks ties)."""
    t = title or ""
    if NOISE.search(t): return None
    for cat, lat, non in _RX:
        if (lat and lat.search(t)) or (non and non.search(t)): return cat
    return None
