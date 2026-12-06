#!/usr/bin/env python3
"""One image per rank 7+ story: the quality gate, and the single store the X post, the /wire/<id> hero and the share card all read.

Matt, Dec 4 2026 (t519u, t520u): "Images need to look wonderful." "Linked photos to story page."

  gate(jpeg, meta)       strict, deterministic quality gate (Pillow only). Used by the scanner (x7_poster) before anything is built into a post,
                         again right before posting, and by the web node when it accepts the image. Returns (ok, reasons, metrics).
  register(cid, ...)     web node only: verify the gate, store /var/data/story_images/<cid>.jpg + .json (sha256 is the identity)
  get(cid)               {"sha", "w", "h", "credits", ...} or None;  url(cid) -> absolute share-card URL or None
  hero(cid)              what story_v4 renders as the hero;  og_url(cid)  what og.tags emits as og:image / twitter:image

Kill switches: BN_STORY_IMAGE_LIVE=0 (web node: the page and og tags ignore stored images, back to the topic card / photo), X7_IMAGE_GATE=0
(scanner: x7 skips this gate and the page link, i.e. the pre-t519u behaviour).
Credits (free-license credit) are stored with the image and shown on the website only. They are never drawn into the pixels and never put in the X post."""
import hashlib, io, json, os, re, threading, time

from PIL import Image, ImageChops, ImageFilter, ImageStat

SITE = "https://blackout.network"
DIRS = ("/var/data/story_images", os.path.join(os.path.dirname(os.path.abspath(__file__)), "story_images_local"))
CID = re.compile(r"^(?:[0-9a-f]{16}|h-[0-9a-f]{6,40})$")
MAX_BYTES = 4_000_000
_LK = threading.Lock()
_MEM = {}               # cid -> (checked_at, record|None)
_TTL = 20.0

# ------------------------------------------------------------------ thresholds (calibrated on the Dec 3-4 2026 rank 7+ candidates, see release notes)
T = {
    "min_w": 1200,              # px wide, native (never upscaled)
    "min_h": 600,
    "aspect": (1.70, 2.00),     # ~1.91:1 summary_large_image; 16:9 (1.78) keeps text inside the middle 80% so X's 1:1 crop works too
    "min_bytes": 40_000,
    "min_lap_p90": 800.0,        # Laplacian variance of the sharpest-10% 40 px tiles (radar/map cards measure 1600-2500; an image upscaled from 800 px measures ~640, a 1 px blur ~300)
    "min_lap_global": 4.0,
    "min_detail_ratio": 2.0,    # Laplacian variance of the image / of the same image after a 2x down-up round trip (our cards measure 3.2-5.3; upscaled 1.5-1.9, blurred about 1.0-1.3)
    "max_qavg": 18.0,           # mean luma quantisation step (JPEG quality ~85 and up; q92 is about 9)
    "max_blockiness": 1.30,     # mean |gradient| on 8 px block edges / elsewhere
    "min_std": 14.0,            # luminance spread: below this it is a blank or placeholder image
    "max_bar_frac": 0.035,      # letterbox / pillarbox bar thickness (share of the dimension)
    "min_look": 75.0,           # vision "looks wonderful" score (0-100)
}
_BANNED_HASHES = []              # dHash (hex) of images that must never ship: the lowercase-b share logo and other placeholders (filled lazily)


def _truthy(v, d="1"):
    return str(v if v is not None else d).strip().lower() in ("1", "true", "yes", "on")


def gate_on(env=None):
    return _truthy((env if env is not None else os.environ).get("X7_IMAGE_GATE"), "1")


def live_on(env=None):
    return _truthy((env if env is not None else os.environ).get("BN_STORY_IMAGE_LIVE"), "1")


# ------------------------------------------------------------------ metrics
_LAP = ImageFilter.Kernel((3, 3), [0, 1, 0, 1, -4, 1, 0, 1, 0], scale=1, offset=128)


def _lap(gray):
    return gray.filter(_LAP)


def _var(img):
    return ImageStat.Stat(img).var[0]


def sharpness(gray, tile=40):
    """(global Laplacian variance, 90th percentile of the per-tile variance)."""
    lap = _lap(gray)
    w, h = lap.size
    vs = []
    for y in range(0, h - tile + 1, tile):
        for x in range(0, w - tile + 1, tile):
            vs.append(ImageStat.Stat(lap.crop((x, y, x + tile, y + tile))).var[0])
    vs.sort()
    p90 = vs[int(len(vs) * 0.9)] if vs else 0.0
    return _var(lap), p90


def detail_ratio(gray):
    """Laplacian variance of the image over that of its 2x down-up copy. Real fine detail does not survive the round trip (ratio well above 1);
    an upscaled or already-soft image barely changes (ratio near 1)."""
    w, h = gray.size
    rt = gray.resize((w // 2, h // 2), Image.LANCZOS).resize((w, h), Image.BICUBIC)
    a, b = _var(_lap(gray)), _var(_lap(rt))
    return a / max(b, 0.05)


def blockiness(gray):
    """How much stronger the gradient is on the 8 px JPEG block edges than elsewhere (1.0 = none, 1.3+ = visible blocks)."""
    w, h = gray.size
    res = []
    for axis in (0, 1):
        sh = ImageChops.offset(gray, -1, 0) if axis == 0 else ImageChops.offset(gray, 0, -1)
        d = ImageChops.difference(gray, sh)
        prof = d.resize((w, 1), Image.BOX) if axis == 0 else d.resize((1, h), Image.BOX)
        vals = list(prof.getdata())[:-1]
        edge = [v for i, v in enumerate(vals) if i % 8 == 7]
        rest = [v for i, v in enumerate(vals) if i % 8 != 7]
        if not edge or not rest: continue
        res.append((sum(edge) / len(edge)) / max(sum(rest) / len(rest), 0.05))
    return max(res) if res else 1.0


def qavg(im):
    q = getattr(im, "quantization", None) or {}
    t = q.get(0)
    if not t: return None
    return sum(t) / len(t)


def bars(gray):
    """Fraction of the height / width taken by a flat letterbox / pillarbox bar on each side. A bar only counts when its edge is abrupt: the
    content right after it has a clearly different brightness (a dark ocean edge on a night map is not a bar)."""
    w, h = gray.size
    rows = [ImageStat.Stat(gray.crop((0, y, w, y + 1))).stddev[0] for y in range(h)]
    cols = [ImageStat.Stat(gray.crop((x, 0, x + 1, h))).stddev[0] for x in range(w)]
    def run(seq):
        n = 0
        for v in seq:
            if v < 1.2: n += 1
            else: break
        return n
    def abrupt(box_bar, box_next):
        return abs(ImageStat.Stat(gray.crop(box_bar)).mean[0] - ImageStat.Stat(gray.crop(box_next)).mean[0]) > 15
    out = {}
    n = run(rows); out["top"] = n / h if n and abrupt((0, 0, w, n), (0, n, w, min(h, n + 6))) else 0.0
    n = run(reversed(rows)); out["bottom"] = n / h if n and abrupt((0, h - n, w, h), (0, max(0, h - n - 6), w, h - n)) else 0.0
    n = run(cols); out["left"] = n / w if n and abrupt((0, 0, n, h), (n, 0, min(w, n + 6), h)) else 0.0
    n = run(reversed(cols)); out["right"] = n / w if n and abrupt((w - n, 0, w, h), (max(0, w - n - 6), 0, w - n, h)) else 0.0
    return out


def dhash(gray, n=8):
    s = gray.resize((n + 1, n), Image.LANCZOS)
    px = list(s.getdata()); bits = 0
    for y in range(n):
        for x in range(n):
            bits = (bits << 1) | (1 if px[y * (n + 1) + x] > px[y * (n + 1) + x + 1] else 0)
    return f"{bits:016x}"


def _banned():
    if _BANNED_HASHES: return _BANNED_HASHES
    try:
        import base64
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "brand", "share-logo-1200.b64")
        im = Image.open(io.BytesIO(base64.b64decode(open(p, "rb").read()))).convert("L")
        _BANNED_HASHES.append(dhash(im))
    except Exception:
        _BANNED_HASHES.append("")
    return _BANNED_HASHES


def _ham(a, b):
    return bin(int(a, 16) ^ int(b, 16)).count("1")


# ------------------------------------------------------------------ the gate
def gate(jpg, meta=None, vision=None, env=None):
    """(ok, reasons, metrics). `meta` may carry source_w / source_h (the native size of a third-party photo before our crop) and third_party (bool).
    `vision` is the strict vision verdict dict from x7_poster.vision_check (None when vision was not run): required for a third-party photo,
    optional for a card the publisher composed itself from public-domain layers."""
    meta = meta or {}
    t = dict(T)
    why, m = [], {}
    if not isinstance(jpg, (bytes, bytearray)) or jpg[:2] != b"\xff\xd8":
        return False, ["not a JPEG"], m
    if len(jpg) > MAX_BYTES: why.append(f"file too large ({len(jpg)} bytes)")
    m["bytes"] = len(jpg)
    if len(jpg) < t["min_bytes"]: why.append(f"file too small ({len(jpg)} bytes: flat or heavily compressed)")
    try:
        im = Image.open(io.BytesIO(jpg)); im.load()
    except Exception as ex:
        return False, [f"unreadable image ({type(ex).__name__})"], m
    if im.format != "JPEG": return False, ["not a JPEG"], m
    w, h = im.size
    m.update(w=w, h=h, aspect=round(w / h, 3))
    if w < t["min_w"]: why.append(f"too small: {w} px wide, need {t['min_w']}")
    if h < t["min_h"]: why.append(f"too short: {h} px")
    if not (t["aspect"][0] <= w / h <= t["aspect"][1]): why.append(f"aspect {w / h:.2f}:1 outside {t['aspect'][0]}-{t['aspect'][1]} (crop badly for summary_large_image)")
    sw = meta.get("source_w")
    if sw is not None:
        m["source_w"] = sw
        if sw < t["min_w"]: why.append(f"source photo only {sw} px wide: would be upscaled")
    if meta.get("upscaled"): why.append("image was upscaled")
    if not (w >= 64 and h >= 64): return False, why, m
    gray = im.convert("L")
    st = ImageStat.Stat(gray); m["std"] = round(st.stddev[0], 1); m["mean"] = round(st.mean[0], 1)
    if st.stddev[0] < t["min_std"]: why.append(f"flat or placeholder image (luminance spread {st.stddev[0]:.1f})")
    lg, lp = sharpness(gray); dr = detail_ratio(gray)
    m.update(lap_global=round(lg, 1), lap_p90=round(lp, 1), detail_ratio=round(dr, 2))
    if lp < t["min_lap_p90"]: why.append(f"blurry: sharpest tiles Laplacian variance {lp:.0f} < {t['min_lap_p90']:.0f}")
    if lg < t["min_lap_global"]: why.append(f"blurry: global Laplacian variance {lg:.1f} < {t['min_lap_global']}")
    if dr < t["min_detail_ratio"]: why.append(f"soft or upscaled: detail ratio {dr:.2f} < {t['min_detail_ratio']}")
    qa = qavg(im); m["qavg"] = None if qa is None else round(qa, 1)
    if qa is not None and qa > t["max_qavg"]: why.append(f"heavy JPEG compression (mean quant step {qa:.1f} > {t['max_qavg']})")
    bk = blockiness(gray); m["blockiness"] = round(bk, 3)
    if bk > t["max_blockiness"]: why.append(f"visible JPEG blocking ({bk:.2f} > {t['max_blockiness']})")
    br = bars(gray); m["bars"] = {k: round(v, 3) for k, v in br.items()}
    bad = {k: v for k, v in br.items() if v > t["max_bar_frac"]}
    if meta.get("kind") == "alert_card": bad.pop("top", None)      # v6 globe card: the dark space above the horizon is by design (under the pill)
    if bad: why.append("letterbox or flat bar on " + ", ".join(f"{k} {v:.0%}" for k, v in bad.items()))
    try:
        dh = dhash(gray)
        for b in _banned():
            if b and _ham(dh, b) <= 6: why.append("matches a banned placeholder / logo image")
    except Exception:
        pass
    if vision is not None:
        for k, label in (("watermark_or_logo", "watermark or logo"), ("stray_text", "stray text overlay"), ("credit_text", "credit text in the image"),
                         ("burned_caption", "burned-in caption"), ("letterbox_or_stretched", "letterboxed or stretched"), ("blurry", "blurry"),
                         ("artifacts", "heavy compression artifacts"), ("placeholder", "placeholder or logo-only image")):
            if vision.get(k): why.append("vision: " + label)
        look = vision.get("looks_wonderful")
        m["look"] = look
        if isinstance(look, (int, float)) and look < t["min_look"]: why.append(f"vision: looks {look:.0f}/100, need {t['min_look']:.0f}")
        if look is None: why.append("vision: no look score")
    elif meta.get("third_party"):
        why.append("third-party photo needs the vision check (unavailable)")
    return (not why), why, m


# ------------------------------------------------------------------ store (web node)
def _dir(create=True):
    for d in DIRS:
        try:
            if create: os.makedirs(d, exist_ok=True)
            if os.path.isdir(d) and os.access(d, os.W_OK): return d
        except OSError:
            continue
    return None


def _read_dirs():
    return [d for d in DIRS if os.path.isdir(d)]


def valid_cid(cid):
    return bool(CID.match(str(cid or "")))


def get(cid, fresh=False):
    """The stored record for a story (cached for a few seconds; one stat-sized read), or None. Never raises."""
    if not valid_cid(cid) or not live_on(): return None
    now = time.time()
    hit = _MEM.get(cid)
    if hit and not fresh and now - hit[0] < _TTL: return hit[1]
    rec = None
    for d in _read_dirs():
        try:
            with open(os.path.join(d, cid + ".json")) as f: r = json.load(f)
            if os.path.exists(os.path.join(d, cid + ".jpg")) and r.get("sha"): rec = r; rec["_dir"] = d; break
        except (OSError, ValueError):
            continue
    if len(_MEM) > 2000: _MEM.clear()
    _MEM[cid] = (now, rec)
    return rec


def jpeg_path(cid):
    r = get(cid)
    return os.path.join(r["_dir"], cid + ".jpg") if r else None


def url(cid):
    r = get(cid)
    return f"{SITE}/og/story/{cid}.jpg?v={r['sha'][:10]}" if r else None


def og_url(cid):
    return url(cid)


def hero(cid):
    """The hero record story_v4 renders: src (same-origin, same bytes as the share card), alt, credits (website only), license text."""
    r = get(cid)
    if not r: return None
    return {"src": f"/og/story/{cid}.jpg?v={r['sha'][:10]}", "w": r["w"], "h": r["h"], "alt": r.get("alt") or "", "credits": r.get("credits") or [],
            "sha": r["sha"], "kind": r.get("kind") or "", "credit_line": credit_line(r)}


def credit_line(r):
    """'Image: NOAA NEXRAD composite reflectivity, NOAA/NASA GOES-East ABI GeoColor, ... Public domain (U.S. Government work).' Website only."""
    names, lics = [], []
    for c in (r.get("credits") or []):
        what = re.sub(r"\s*\([^)]*\)\s*$", "", str(c.get("what") or "")).strip(); lic = str(c.get("license") or "").strip()
        if what: names.append(what)
        if lic: lics.append(lic)
    if not names: return ""
    lic = list(dict.fromkeys(lics))
    return "Image: " + ", ".join(dict.fromkeys(names)) + ". " + (lic[0] if len(lic) == 1 else "; ".join(lic)) + "."


def register(cid, jpg, credits, meta=None, alt="", kind="", sha=None, env=None):
    """Web node. Verify and store. Returns (code, dict). The caller (scanner) sends the exact bytes it will post to X; sha256 ties them together."""
    if not valid_cid(cid): return 400, {"error": "bad id"}
    if not isinstance(jpg, (bytes, bytearray)): return 400, {"error": "no image"}
    real = hashlib.sha256(jpg).hexdigest()
    if sha and sha != real: return 400, {"error": "sha mismatch"}
    ok, why, m = gate(bytes(jpg), meta or {}, None, env)
    if not ok: return 422, {"error": "image gate", "reasons": why[:8], "metrics": m}
    clean = []
    for c in (credits or [])[:6]:
        if isinstance(c, dict): clean.append({"what": str(c.get("what") or "")[:160], "license": str(c.get("license") or "")[:80], "url": str(c.get("url") or "")[:300] if str(c.get("url") or "").startswith("https://") else ""})
    d = _dir()
    if not d: return 503, {"error": "no storage"}
    rec = {"cid": cid, "sha": real, "w": m["w"], "h": m["h"], "bytes": m["bytes"], "credits": clean, "alt": str(alt or "")[:200], "kind": str(kind or "")[:40],
           "stored_at": int(time.time()), "gate": {k: m[k] for k in ("lap_p90", "detail_ratio", "qavg", "blockiness", "std") if k in m}}
    with _LK:
        for ext, data in (("jpg", bytes(jpg)), ("json", json.dumps(rec, separators=(",", ":")).encode())):
            tmp = os.path.join(d, f".{cid}.{ext}.tmp")
            with open(tmp, "wb") as f: f.write(data)
            os.replace(tmp, os.path.join(d, f"{cid}.{ext}"))
    _MEM.pop(cid, None)
    try:      # a cached /wire/<id> page must not hide the new hero for the 90 s page-cache window
        import story_v4
        for k in [k for k in list(story_v4._LC) if k and k[0] == cid]: story_v4._LC.pop(k, None)
    except Exception:
        pass
    return 200, {"ok": True, "sha": real, "url": f"{SITE}/og/story/{cid}.jpg?v={real[:10]}", "w": m["w"], "h": m["h"]}


def handle_get(path, qs=None):
    """/og/story/<cid>.jpg -> (200, jpeg, 'image/jpeg', headers) or (404, ...). The ?v=<sha10> in the URL makes it immutable."""
    m = re.match(r"^/og/story/([0-9a-f]{16}|h-[0-9a-f]{6,40})\.jpg$", path or "")
    if not m: return 404, {"error": "not found"}
    p = jpeg_path(m.group(1))
    if not p: return 404, {"error": "not found"}
    try:
        with open(p, "rb") as f: body = f.read()
    except OSError:
        return 404, {"error": "not found"}
    return 200, body, "image/jpeg", {"Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"}
