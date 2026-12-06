"""Verified photo search for x7 (Dec 6 2026, Matt pt667u / R-061: "only use images that it's 100% sure about ... find images that you can verify").

Used ONLY for stories that are not place-driven threats (crime, crash, disease, cyber, unrest, UAP, space...). Place-driven threats (weather, quake, fire,
flood, outage, conflict) always use the generated labeled map card and never come through here.

search(it) looks for FREE-LICENSE photos (Wikimedia Commons + Openverse: public domain, CC0, CC BY, CC BY-SA; never NC/ND), keeps only large landscape
JPEGs, and returns candidates. A candidate is "verified" only when ALL of these hold (verify_one):
  * licence is free and read from the source's own metadata;
  * the vision model says the picture shows the story's subject AND event type, contradicts nothing in the story, has no watermark/logo/credit text,
    no burned-in text, no identifiable private person, no gore, and reports confidence >= MIN_CONF (85);
  * the PLACE is confirmed (the photo's own title/description/categories name the story's place, or vision recognises it) when the story has a place;
  * the source URL and the pixels are not a repeat of any image already used (ledger).
Nothing here posts. The caller composes the v6 card on the photo and runs the usual image gate + card QA + unique-card checks on the result.
Kill switch: X7_PHOTO_SEARCH=0.
"""
import io, json, re, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

UA = "BLACKOUTNETWORK-x7/1.0 (https://blackout.network/; hello@blackout.network)"
MIN_CONF = 85.0
MIN_W, MIN_H = 1600, 840
MAX_BYTES = 9_000_000
SEARCH_BUDGET_S = 5.0          # candidate search (both sources, in parallel)
VERIFY_BUDGET_S = 14.0         # download + vision of up to MAX_VERIFY candidates, in parallel
MAX_VERIFY = 4
FREE = re.compile(r"^(public domain|pd\b|pdm|cc0|cc[ -]by(?:[ -]sa)?(?:[ -]\d\.\d)?\b|u\.?s\.? (?:government|federal)|attribution)", re.I)
NOT_FREE = re.compile(r"(\bnc\b|-nc|non ?commercial|\bnd\b|-nd|no ?deriv)", re.I)
NON_PHOTO = re.compile(r"\b(logo|map|diagram|chart|flag|coat of arms|seal|icon|screenshot|poster|illustration|painting|drawing|svg|stamp|banner|collage|infographic|census|lccn|habs|historic american|postcard|scan|document|plaque|memorial|grave)\b|\b1[0-9]{3}\b|\b19[0-8][0-9]\b", re.I)
NO_PLACE_KINDS = {"space", "cyber", "uap"}

# what a photo of this kind of story looks like (search terms); the vision check decides whether a candidate really matches
EVENT_TERMS = [
    (r"\bshooting|\bgunman|\bgunfire|\bshot\b|\bhomicide|\bmurder|\bstabbing|\bkidnap|\bhostage|\bmanhunt", ["police", "police car", "police tape"]),
    (r"\bplane crash|\baircraft|\bjet\b|\bairliner|\bhelicopter", ["airplane", "aircraft", "airport"]),
    (r"\btrain\b|\brail", ["train", "railway"]),
    (r"\bbus\b|\bcrash|\bcollision|\bpileup", ["highway", "ambulance", "traffic"]),
    (r"\bransomware|\bhack|\bbreach|\bcyber", ["data center", "server room", "computer"]),
    (r"\boutbreak|\bvirus|\bebola|\bcholera|\bmeasles|\bflu\b|\bhospital|\bhealth", ["hospital", "ambulance", "clinic"]),
    (r"\bprotest|\bclashes|\briot|\bunrest|\bdemonstrat", ["protest", "demonstration", "crowd"]),
    (r"\bsolar|\bgeomagnetic|\bcoronal|\bflare|\baurora", ["solar flare", "aurora", "sun"]),
    (r"\bufo|\buap|\bunidentified", ["night sky", "sky"]),
    (r"\bfire\b|\bwildfire|\bblaze", ["fire", "firefighters"]),
    (r"\bsubway|\btransit|\bmetro", ["subway", "train station"]),
    (r"\bbridge", ["bridge"]), (r"\bschool", ["school"]), (r"\bprison|\binmate|\bjail", ["prison"]),
]
KIND_TERMS = {"crime": ["police", "police car"], "wreck": ["highway", "ambulance"], "disease": ["hospital"], "cyber": ["data center"],
              "unrest": ["protest"], "space": ["solar flare"], "uap": ["night sky"]}

_VERIFY_SYS = (
    "You are the picture editor for a breaking-news account. You get ONE candidate photo and a story. Decide whether the photo can honestly illustrate "
    "the story as a REPRESENTATIVE picture (it need not be from the event itself, but it must not suggest anything false). Be strict: if unsure, say no. "
    "Reply with JSON only: "
    '{"subject_match": bool (the photo clearly shows the kind of subject the story is about, e.g. police vehicles or officers for a police incident, an aircraft for an aviation story, '
    'a hospital or ambulance for a medical emergency, servers or a data center for a cyberattack, a crowd for a protest), '
    '"event_type_match": bool (a typical, honest illustration of THIS category of event; false if it shows something unrelated, a different kind of event, a memorial, a building exterior with no link to the event, or anything that implies the wrong thing), '
    '"place_match": "yes" | "no" | "unknown" (the place named in the story is recognisable in the photo or on a visible sign; "unknown" if it cannot be told), '
    '"contradicts_story": bool (season, country, vehicle type, scale, anything that clashes with the story), '
    '"identifiable_person": bool (a recognisable individual person is the subject of the photo), "gore": bool, '
    '"watermark_or_logo": bool, "credit_text": bool, "burned_text": bool, "looks_wonderful": 0-100 (sharp, well framed, strong composition, good light), '
    '"confidence": 0-100 (how sure you are that this photo is a correct, honest illustration of THIS story), "reason": "<=20 words"}')


def _get_json(url, timeout, opener=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with (opener or urllib.request.urlopen)(req, timeout=timeout) as r:
        return json.loads(r.read(3_000_000).decode("utf-8", "replace"))


def free_license(lic):
    lic = (lic or "").strip()
    return bool(lic) and bool(FREE.match(lic)) and not NOT_FREE.search(lic)


def place_of(it):
    """The story's own place: first part of its loc, plus the state/country parts for matching."""
    loc = re.sub(r"\s+", " ", str(it.get("loc") or "")).strip(" ,")
    parts = [p.strip() for p in loc.split(",") if p.strip()]
    return (parts[0] if parts else ""), [p for p in parts if len(p) > 2]


def queries(it):
    """Search queries, best first: '<place> <event noun>', then the bare event noun (the place is still verified later)."""
    place, _ = place_of(it)
    h = str(it.get("h") or "")
    terms = []
    for rx, ts in EVENT_TERMS:
        if re.search(rx, h, re.I):
            terms += [t for t in ts if t not in terms]
    for t in KIND_TERMS.get(it.get("k"), []):
        if t not in terms: terms.append(t)
    out = []
    if it.get("k") in NO_PLACE_KINDS or not place:
        out += terms[:4]                                  # the picture is of the kind of event, not a place: search the subject first
    names = []
    for m in re.finditer(r"\b([A-Z][\w'.-]+(?:\s+(?:of|de|del|the|and)?\s*[A-Z][\w'.-]+){1,4})", h):
        n = m.group(1).strip()
        if n.lower().split()[0] not in ("the", "police", "officials", "gunman") and n not in names: names.append(n)
    if place:
        for t in terms[:3]: out.append(f"{place} {t}")
        for n in names[:2]: out.append(n)
        out.append(place)
    seen, res = set(), []
    for q in out:
        if q.lower() not in seen: seen.add(q.lower()); res.append(q)
    return res[:6]


def event_words(it):
    """The event-type words a good caption would contain (the search terms for this kind of story)."""
    h = str(it.get("h") or ""); ws = []
    for rx, ts in EVENT_TERMS:
        if re.search(rx, h, re.I): ws += ts
    ws += KIND_TERMS.get(it.get("k"), [])
    out = set()
    for w in ws:
        for t in re.findall(r"[a-z]+", w.lower()):
            if len(t) > 3 and t not in ("tape", "room"): out.add(t)
    return out


def relevance(it, cand):
    """Cheap pre-rank from the candidate's own caption/title/categories: event words count double, the story's place once. Higher is better."""
    t = " " + re.sub(r"[^a-z0-9 ]+", " ", str(cand.get("text") or cand.get("title") or "").lower()) + " "
    sc = 2 * sum(1 for w in event_words(it) if f" {w}" in t)
    place, _ = place_of(it)
    if place and place_in_text(it, t): sc += 1
    return sc


def _commons(q, timeout, opener=None):
    u = ("https://commons.wikimedia.org/w/api.php?action=query&format=json&generator=search&gsrnamespace=6&gsrlimit=8&prop=imageinfo&iiprop=url|size|mime|extmetadata"
         "&iiurlwidth=2400&iiextmetadatafilter=LicenseShortName|ImageDescription|Categories|Artist&gsrsearch=" + urllib.parse.quote(q + " filetype:bitmap"))
    d = _get_json(u, timeout, opener)
    out = []
    for p in (d.get("query") or {}).get("pages", {}).values():
        ii = (p.get("imageinfo") or [{}])[0]; em = ii.get("extmetadata") or {}
        v = lambda k: re.sub(r"<[^>]+>", " ", str((em.get(k) or {}).get("value") or ""))
        out.append({"src": "commons", "title": str(p.get("title") or "").replace("File:", ""), "url": ii.get("thumburl") or ii.get("url"), "orig": ii.get("url"),
                    "page": ii.get("descriptionurl"), "w": ii.get("width") or 0, "h": ii.get("height") or 0, "mime": ii.get("mime") or "", "license": v("LicenseShortName"),
                    "credit": re.sub(r"\s+", " ", v("Artist")).strip()[:120], "text": " ".join([str(p.get("title") or ""), v("ImageDescription"), v("Categories")])})
    return out


def _openverse(q, timeout, opener=None):
    u = "https://api.openverse.org/v1/images/?page_size=8&license=cc0,pdm,by,by-sa&size=large&aspect_ratio=wide&q=" + urllib.parse.quote(q)
    d = _get_json(u, timeout, opener)
    out = []
    for r in d.get("results") or []:
        lic = {"cc0": "CC0", "pdm": "Public domain", "by": "CC BY", "by-sa": "CC BY-SA"}.get(str(r.get("license")), "")
        url = r.get("url") or ""
        m = re.match(r"^(https://upload\.wikimedia\.org/wikipedia/commons)/([0-9a-f]/[0-9a-f]{2})/([^/]+)$", url)
        if m: url = f"{m.group(1)}/thumb/{m.group(2)}/{m.group(3)}/2400px-{m.group(3)}"      # a 2400 px rendition, not a 7 MB original
        out.append({"src": "openverse:" + str(r.get("source") or ""), "title": r.get("title") or "", "url": url, "orig": r.get("url"), "page": r.get("foreign_landing_url"),
                    "w": r.get("width") or 0, "h": r.get("height") or 0, "mime": "image/jpeg" if re.search(r"\.jpe?g($|\?)", (r.get("url") or ""), re.I) else (r.get("filetype") or ""),
                    "license": lic, "credit": str(r.get("creator") or "")[:120],
                    "text": " ".join([str(r.get("title") or "")] + [str(t.get("name") or "") for t in (r.get("tags") or [])])})
    return out


def search(it, budget_s=SEARCH_BUDGET_S, opener=None):
    """Free-license candidates (large landscape JPEGs, non-photo material removed), best query first, no duplicates. Never raises."""
    qs = queries(it)
    if not qs: return []
    t_end = time.time() + budget_s
    jobs = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for i, q in enumerate(qs[:4]):
            jobs.append((i, 0, ex.submit(_commons, q, budget_s, opener)))
            jobs.append((i, 1, ex.submit(_openverse, q, budget_s, opener)))
        got = []
        for i, s, f in jobs:
            try: got.append((i, s, f.result(timeout=max(0.1, t_end - time.time()))))
            except Exception: continue
    got.sort(key=lambda x: (x[0], x[1]))
    seen, out = set(), []
    for i, s, lst in got:
        for c in lst:
            u = c.get("url") or ""
            if not u or u in seen: continue
            seen.add(u)
            tk = re.sub(r"\W+", "", str(c.get("title") or "").lower())
            if tk and tk in seen: continue
            seen.add(tk)
            if not free_license(c.get("license")): continue
            if c.get("w", 0) < MIN_W or c.get("h", 0) < MIN_H or c["w"] / max(1, c["h"]) < 1.25: continue
            if "jpeg" not in str(c.get("mime") or "").lower() and not re.search(r"\.jpe?g($|\?)", u, re.I): continue
            if NON_PHOTO.search(c.get("title") or ""): continue
            out.append(c)
    out.sort(key=lambda c: -relevance(it, c))          # stable: equal relevance keeps search order (best query first)
    return out


def place_in_text(it, text):
    """True when the photo's own metadata names the story's place (city, or a named region/country part)."""
    place, parts = place_of(it)
    t = re.sub(r"[^a-z0-9 ]+", " ", str(text or "").lower())
    for p in ([place] if place else []):
        if re.search(r"\b" + re.escape(re.sub(r"[^a-z0-9 ]+", " ", p.lower()).strip()) + r"\b", t): return True
    return False


def decide(it, cand, v, min_conf=MIN_CONF):
    """(ok, reasons) from the vision verdict `v` and the candidate's own metadata. Pure: no network."""
    why = []
    if not isinstance(v, dict): return False, ["no vision verdict"]
    try: conf = float(v.get("confidence"))
    except (TypeError, ValueError): conf = 0.0
    if conf < min_conf: why.append(f"vision confidence {conf:g} < {min_conf:g}")
    if v.get("subject_match") is not True: why.append("subject does not match")
    if v.get("event_type_match") is not True: why.append("event type does not match")
    if v.get("contradicts_story") is not False: why.append("contradicts or may contradict the story")
    for k in ("identifiable_person", "gore", "watermark_or_logo", "credit_text", "burned_text"):
        if v.get(k) is not False: why.append(k)
    try:
        if float(v.get("looks_wonderful")) < 75: why.append("looks_wonderful < 75")
    except (TypeError, ValueError): why.append("no look score")
    place, _ = place_of(it)
    if place and it.get("k") not in NO_PLACE_KINDS:
        pm = str(v.get("place_match") or "unknown").lower()
        if pm == "no": why.append("place does not match")
        elif not (pm == "yes" or place_in_text(it, cand.get("text"))): why.append("place not confirmed by metadata or vision")
    return (not why), why


def cover_crop(jpg, w=2400, h=1260):
    """Cover-crop to 2400x1260 (2x the 1200x630 card), centered a little above middle (subjects sit high), graded darker for the card's text. -> PIL RGBA or raises."""
    from PIL import Image, ImageEnhance
    im = Image.open(io.BytesIO(jpg)); im.load(); im = im.convert("RGB")
    if im.size[0] < 1600: raise ValueError(f"photo only {im.size[0]} px wide")
    sc = max(w / im.size[0], h / im.size[1])
    if sc > 1.0: raise ValueError("photo would be upscaled")           # never upscale: sharp or nothing
    nw, nh = round(im.size[0] * sc), round(im.size[1] * sc)
    im = im.resize((nw, nh), Image.LANCZOS)
    x0 = (nw - w) // 2; y0 = max(0, min(nh - h, round((nh - h) * 0.42)))
    im = im.crop((x0, y0, x0 + w, y0 + h))
    im = ImageEnhance.Brightness(im).enhance(0.82); im = ImageEnhance.Color(im).enhance(0.92)
    return im.convert("RGBA")


def verify_one(it, cand, vision, download, ledger_dup, deadline):
    """Download one candidate, verify it. -> (ok, reasons, jpg_bytes|None, verdict|None). `vision(jpg, story_line)` -> dict|None; `download(url)` -> bytes;
    `ledger_dup(url, body)` -> dup record|None. Pure orchestration, injectable for tests."""
    try:
        if time.time() > deadline: return False, ["out of time"], None, None
        dup = ledger_dup(cand.get("orig") or cand.get("url"), None)
        if dup: return False, [f"source url already used ({dup.get('why')})"], None, None
        body = download(cand["url"])
        if not body or body[:2] != b"\xff\xd8": return False, ["not a JPEG"], None, None
        dup = ledger_dup(cand.get("orig") or cand.get("url"), body)
        if dup: return False, [f"repeats a used image ({dup.get('why')})"], None, None
        line = f"{it.get('h')} | place: {it.get('loc') or 'n/a'} | kind: {it.get('k')} | photo title: {cand.get('title')}"
        v = vision(body, line)
        ok, why = decide(it, cand, v)
        return ok, why, body, v
    except Exception as ex:
        return False, [f"{type(ex).__name__}: {str(ex)[:100]}"], None, None


def pick(it, cands, vision, download, ledger_dup, budget_s=VERIFY_BUDGET_S, max_verify=MAX_VERIFY):
    """Verify the best candidates in parallel; the first (by search rank) that verifies wins. -> (cand, jpg, verdict, log) or (None, None, None, log)."""
    t_end = time.time() + budget_s
    log = []
    top = cands[:max_verify]
    if not top: return None, None, None, ["no free-license candidates"]
    with ThreadPoolExecutor(max_workers=len(top)) as ex:
        futs = [(c, ex.submit(verify_one, it, c, vision, download, ledger_dup, t_end)) for c in top]
        res = []
        for c, f in futs:
            try: res.append((c,) + f.result(timeout=max(0.1, t_end - time.time())))
            except Exception as e: res.append((c, False, [f"timeout {type(e).__name__}"], None, None))
    for c, ok, why, body, v in res:
        log.append(f"{c.get('src')} '{(c.get('title') or '')[:50]}' {c.get('license')}: " + ("VERIFIED" if ok else "; ".join(why[:3])))
    for c, ok, why, body, v in res:
        if ok: return c, body, v, log
    return None, None, None, log
