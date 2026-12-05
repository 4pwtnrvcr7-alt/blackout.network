"""Lightweight per-story share card for /wire/<id> (Matt t615u, Dec 5 2026, CD-109 follow-up to CD-104).

Why: the topic catalog is finite and one-use (image_ledger), so once a topic's images are claimed a later story would repeat one. This card is
generated per story, so it is unique by construction, and it is still registered in the same ledger and checked against it.

Cheap: Pillow only, no network, no numpy. The background is drawn at 600x315 and upscaled, only the text is drawn at 2x. About 100-200 ms once,
then a disk copy (/var/data/share_lite/<id>.jpg) is served. One render at a time (a lock), so a crawler burst cannot load the web instance.

Layout follows the critical-alert card rules (blackout-network-critical-alert-social-cards): 1200x630, all text inside x 311-889 (X's 1:1 crop),
pill at the top (red CRITICAL ALERT for rank 7+ only, otherwise the topic in its colour), the full headline (never trimmed, the font steps down
instead), a stat block of real facts only (WHEN / WHERE / RANK, a row is left off rather than guessed), lowercase blackout.network at the bottom.
Never the lowercase b logo, no yellow, red only for rank 7+. Route: GET /og/card/<id>.jpg (h- ids and 16-hex ids)."""
import hashlib, io, math, os, random, re, threading, time
from datetime import datetime, timezone

from PIL import Image, ImageDraw, ImageFilter

W, H = 1200, 630
CX, X0, X1 = 600, 311, 889
SITE = "https://blackout.network"
VERSION = "lite1"
ID_RE = re.compile(r"^(?:h-[0-9a-f]{6,40}|[0-9a-f]{16})$")
DIRS = ("/var/data",)
_LK = threading.Lock()
_MEM = {}

RED = (235, 33, 26)
PAL = {   # topic -> (base glow, accent) : strong deliberate colours, no yellow
    "weather": ((18, 70, 150), (86, 176, 255)), "quake": ((120, 60, 20), (255, 150, 70)), "fire": ((130, 40, 14), (255, 120, 60)),
    "conflict": ((110, 20, 28), (255, 96, 84)), "war": ((110, 20, 28), (255, 96, 84)), "crime": ((70, 36, 120), (186, 140, 255)),
    "health": ((12, 100, 96), (80, 224, 200)), "cyber": ((20, 60, 150), (90, 160, 255)), "space": ((16, 100, 70), (80, 235, 160)),
    "markets": ((16, 100, 70), (80, 235, 160)), "crypto": ((60, 50, 140), (150, 140, 255)), "uap": ((20, 100, 60), (120, 255, 150)),
    "politics": ((30, 56, 120), (130, 170, 255)), "grid": ((90, 56, 14), (255, 160, 70)), "outage": ((90, 56, 14), (255, 160, 70)),
}
DEFAULT_PAL = ((24, 52, 110), (120, 170, 245))


def _pal(cat, rank):
    c = str(cat or "").lower()
    for k, v in PAL.items():
        if k in c: return v
    return DEFAULT_PAL


def _dir():
    for d in DIRS:
        if os.path.isdir(d) and os.access(d, os.W_OK):
            p = os.path.join(d, "share_lite")
            try: os.makedirs(p, exist_ok=True); return p
            except OSError: return None
    return None


def url_path(cid):
    return f"/og/card/{cid}.jpg"


def url(cid, title=None):
    """The og:image URL for a story. v= is stable per story + headline (the bytes are cached, so it never needs the render)."""
    h = hashlib.sha1(f"{VERSION}|{cid}|{title or ''}".encode("utf-8", "replace")).hexdigest()[:8]
    return f"{SITE}{url_path(cid)}?v={VERSION}-{h}"


# ------------------------------------------------------------------ facts (real only)
def _et(ts):
    try:
        from zoneinfo import ZoneInfo
        d = datetime.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).astimezone(ZoneInfo("America/New_York"))
        return d.strftime("%b %-d, %-I:%M %p ET")
    except Exception:
        return ""


def facts(cid, title=None, rank=None, category=None):
    """Title, rank, category, place, time and pin for the card, from the story store when it can be read (a failure just leaves a fact off)."""
    f = {"title": title or "", "rank": rank, "cat": category or "", "loc": "", "when": "", "lat": None, "lon": None}
    try:
        import story
        cl, _ = story.load(cid)
        if cl:
            f["title"] = f["title"] or str(cl.get("title") or "")
            f["rank"] = f["rank"] if f["rank"] is not None else cl.get("rank")
            f["cat"] = f["cat"] or str(cl.get("category") or "")
            loc = str(cl.get("location") or "")
            try:
                import geo as _g
                loc = _g.place_label(f["title"], loc) or loc
            except Exception:
                pass
            f["loc"] = loc if loc.count(";") < 2 else ""
            f["when"] = _et(cl.get("first_seen") or cl.get("event_time") or "")
            try: f["lat"], f["lon"] = float(cl.get("lat")), float(cl.get("lon"))
            except (TypeError, ValueError): pass
    except Exception:
        pass
    return f


# ------------------------------------------------------------------ background (cheap, deterministic per story + salt)
def _background(cid, salt, f, pal):
    base, acc = pal
    rnd = random.Random(int(hashlib.sha256(f"{cid}|{salt}".encode()).hexdigest()[:16], 16))
    w, h = W // 2, H // 2
    im = Image.linear_gradient("L").resize((w, h)).transpose(Image.FLIP_TOP_BOTTOM)          # 255 at top -> 0 at bottom
    bg = Image.merge("RGB", [im.point(lambda v, c=c: 6 + int(c * 0.85 * (0.25 + 0.75 * v / 255))) for c in base])
    d = ImageDraw.Draw(bg, "RGBA")
    if f.get("lat") is not None and f.get("lon") is not None:     # the pin decides where the hotspot sits (real place -> real position)
        hx = int((f["lon"] + 180.0) / 360.0 * (w * 0.5) + w * 0.25); hy = int((90.0 - f["lat"]) / 180.0 * (h * 0.30) + h * 0.12)
    else:
        hx = rnd.randint(int(w * 0.30), int(w * 0.70)); hy = rnd.randint(int(h * 0.14), int(h * 0.36))
    hx += rnd.randint(-14, 14); hy += rnd.randint(-8, 8)
    for _ in range(rnd.randint(7, 11)):                           # long seeded arcs: a different line field for every story
        cx = rnd.randint(-w // 2, w + w // 2); cy = rnd.randint(-h // 2, h + h // 2); r = rnd.randint(int(w * 0.25), int(w * 0.9))
        a0 = rnd.randint(0, 359); span = rnd.randint(40, 150)
        d.arc((cx - r, cy - r, cx + r, cy + r), a0, a0 + span, fill=acc + (rnd.randint(70, 130),), width=rnd.choice((2, 2, 3)))
    for i in range(1, 6):                                         # pulse rings round the hotspot
        r = i * rnd.randint(16, 22)
        d.ellipse((hx - r, hy - r, hx + r, hy + r), outline=acc + (max(50, 230 - i * 30),), width=3 if i < 3 else 2)
    for _ in range(rnd.randint(30, 60)):                          # signal points
        x, y = rnd.randint(0, w), rnd.randint(0, int(h * 0.72)); s = rnd.choice((1, 1, 2))
        d.ellipse((x, y, x + s, y + s), fill=acc + (rnd.randint(110, 220),))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0)); gd = ImageDraw.Draw(glow)
    gd.ellipse((hx - 46, hy - 46, hx + 46, hy + 46), fill=acc + (190,)); glow = glow.filter(ImageFilter.GaussianBlur(18))
    bg = Image.alpha_composite(bg.convert("RGBA"), glow)
    d = ImageDraw.Draw(bg); d.ellipse((hx - 4, hy - 4, hx + 4, hy + 4), fill=(228, 240, 255, 255))
    return bg.resize((W, H), Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.8)).convert("RGBA")


# ------------------------------------------------------------------ text
def _wrap(text, font_of, maxw, tw):
    words = text.split(); lines = []; cur = ""
    for w_ in words:
        t = (cur + " " + w_).strip()
        if tw(t, font_of) <= maxw or not cur: cur = t
        else: lines.append(cur); cur = w_
    if cur: lines.append(cur)
    return lines


def fit_headline(title, AC=None):
    """(font px, lines): the whole headline wrapped inside x 311-889, at most 4 lines at the largest size that fits; the size steps down, words are never dropped."""
    if AC is None:
        import alert_card as AC
    S = 2; maxw = (X1 - X0) * S; px = 24; lines = [title]
    for px in (60, 54, 48, 44, 40, 36, 32, 30, 28, 26, 24):
        fnt = AC.F("InterTight-850", px * S)
        lines = _wrap(title, fnt, maxw, lambda t, ff: AC.tw(t, ff, px * -0.01 * S))
        if len(lines) <= 4 and len(lines) * int(px * 1.12) <= 250: break
    return px, lines


def _compose(bg, f, rank, pal):
    import alert_card as AC
    S = 2
    ov = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
    try: r = int(rank)
    except (TypeError, ValueError): r = 0
    base, acc = pal
    # scrims (top ~70% over the top third, bottom ramps to ~88%): drawn on the 1x background so the text stays legible on any seed
    sc = Image.new("RGBA", (W, H), (0, 0, 0, 0)); sd = ImageDraw.Draw(sc)
    for y in range(0, int(H * 0.34)):
        sd.line((0, y, W, y), fill=(0, 0, 0, int(120 * (1 - y / (H * 0.34)) ** 0.9)))
    for y in range(int(H * 0.50), H):
        sd.line((0, y, W, y), fill=(0, 0, 0, int(224 * min(1.0, (y - H * 0.50) / (H * 0.24)))))
    bg = Image.alpha_composite(bg, sc)
    # pill
    label = "CRITICAL ALERT" if r >= 7 else (re.sub(r"[^A-Za-z0-9 &/-]", "", f.get("cat") or "").strip().upper()[:18] or "WIRE")
    pc = RED if r >= 7 else (acc if r < 4 else (235, 112, 30))
    px = 29; fnt = AC.F("InterTight-800", px * S); tr = px * 0.14 * S
    padx, dot, gap = 24 * S, 13 * S, 14 * S
    pw = AC.tw(label, fnt, tr) + 2 * padx + dot + gap
    x0 = CX * S - pw / 2; y0, y1 = 30 * S, 82 * S
    d.rounded_rectangle((x0, y0, x0 + pw, y1), radius=9 * S, fill=pc + (255,))
    d.ellipse((x0 + padx, (y0 + y1) / 2 - dot / 2, x0 + padx + dot, (y0 + y1) / 2 + dot / 2), fill=(255, 255, 255, 255))
    AC.tracked(d, x0 + padx + dot + gap, (y0 + y1) / 2 + AC._cap(fnt) / 2, label, fnt, (255, 255, 255, 255), tr)
    # headline: the whole headline, caps, inside x 311-889; the font steps down instead of trimming
    title = re.sub(r"\s+", " ", str(f.get("title") or "")).strip().upper() or "BLACKOUT.NETWORK"
    px, lines = fit_headline(title, AC)
    fnt = AC.F("InterTight-850", px * S)
    y = 128 + int(px * 0.9)
    for ln in lines:
        for dx, dy, a in ((0, 4, 140), (0, 2, 160)):
            AC.tracked(d, CX * S, (y + dy) * S, ln, fnt, (0, 0, 0, a), px * -0.01 * S, anchor="m")
        AC.tracked(d, CX * S, y * S, ln, fnt, (255, 255, 255, 255), px * -0.01 * S, anchor="m")
        y += int(px * 1.12)
    # stat block: real facts only
    rows = []
    if f.get("when"): rows.append(("WHEN", f["when"], (255, 255, 255, 255)))
    if f.get("loc"): rows.append(("WHERE", f["loc"], (255, 255, 255, 255)))
    if r: rows.append(("RANK", f"{r} of 10" + (" · critical" if r >= 7 else ""), (255, 82, 70, 255) if r >= 7 else (255, 255, 255, 255)))
    lf = AC.F("IBMPlexMono-SemiBold", 27 * S)
    yy = 392 + (3 - len(rows)) * 54
    for lab, val, col in rows[:3]:
        d.line((X0 * S, (yy + 14) * S, X1 * S, (yy + 14) * S), fill=(255, 255, 255, 46), width=S)
        vpx = 36
        while vpx > 24 and AC.tw(val, AC.F("InterTight-700", vpx * S), 0) > (X1 - X0 - 150) * S: vpx -= 2
        vf = AC.F("InterTight-700", vpx * S)
        d.text((X0 * S, (yy + 52) * S), lab, font=lf, fill=(186, 202, 224, 255), anchor="ls")
        d.text((X1 * S, (yy + 52) * S), val, font=vf, fill=col, anchor="rs")
        yy += 54
    # brand
    bf = AC.F("InterTight-780", 30 * S); text = "blackout.network"; btr = 30 * 0.01 * S
    sq, g2 = 14 * S, 12 * S
    bx = CX * S - (sq + g2 + AC.tw(text, bf, btr)) / 2; ym = 606 * S - AC._cap(bf) / 2
    d.rectangle((bx, ym - sq / 2, bx + sq, ym + sq / 2), fill=RED + (255,))
    AC.tracked(d, bx + sq + g2, 606 * S, text, bf, (255, 255, 255, 255), btr)
    ov = ov.resize((W, H), Image.LANCZOS)
    return Image.alpha_composite(bg, ov).convert("RGB")


def render_parts(cid, title=None, rank=None, category=None, salt=0, f=None):
    """(jpeg bytes, background image). The ledger hashes the BACKGROUND: cards of different stories with the same words (two Tornado Warnings for
    Harris, TX) share their text layout, so a perceptual hash of the whole card would call them near-duplicates; the seeded background is the picture."""
    f = f or facts(cid, title, rank, category)
    pal = _pal(f.get("cat"), f.get("rank"))
    bg = _background(cid, salt, f, pal)
    img = _compose(bg, f, f.get("rank"), pal)
    b = io.BytesIO(); img.save(b, "JPEG", quality=88, optimize=False, subsampling=0)
    return b.getvalue(), bg.convert("RGB")


def render(cid, title=None, rank=None, category=None, salt=0, f=None):
    return render_parts(cid, title, rank, category, salt, f)[0]


# ------------------------------------------------------------------ serve: ledger-checked, cached
def _read(p):
    try:
        with open(p, "rb") as fh: return fh.read()
    except OSError:
        return None


def get(cid, title=None, rank=None, category=None):
    """JPEG bytes for /og/card/<cid>.jpg, or None. Rendered once, checked against the image ledger (url / sha / near-duplicate of any OTHER story's
    image; a hit re-renders on a new seed, up to 5 times), then recorded in the ledger and cached on disk."""
    if not ID_RE.match(str(cid or "")): return None
    hit = _MEM.get(cid)
    if hit: return hit
    d = _dir(); p = os.path.join(d, cid + ".jpg") if d else None
    if p:
        b = _read(p)
        if b: _MEM[cid] = b; _trim(); return b
    with _LK:
        hit = _MEM.get(cid)
        if hit: return hit
        f = facts(cid, title, rank, category)
        if not str(f.get("title") or "").strip(): return None        # the story store could not be read just now: no headline-less card, nothing cached, retried next request
        complete = bool(f.get("when") or f.get("loc"))               # a card without its real facts is served but not cached, so it is rebuilt once they can be read
        try: import image_ledger as IL
        except Exception: IL = None
        b = None; dh = ph = None
        for salt in range(6):
            b, bg = render_parts(cid, salt=salt, f=f)
            if IL is None: break
            dh, ph = IL.hashes(bg)
            if not IL.find_dup(url_path(cid), hashlib.sha256(b).hexdigest(), dh, ph, cid): break
        else:
            return None          # six seeds in a row repeat a used image: serve nothing rather than a repeat (x7 refuses it too)
        if IL is not None:
            IL.add(url_path(cid), hashlib.sha256(b).hexdigest(), cid, dh, ph, "wire_lite")
        if p and complete:
            try:
                tmp = p + ".tmp"
                with open(tmp, "wb") as fh: fh.write(b)
                os.replace(tmp, p)
            except OSError: pass
        if complete: _MEM[cid] = b; _trim()
        return b


def _trim():
    while len(_MEM) > 64: _MEM.pop(next(iter(_MEM)))


def handle_get(path, qs=None):
    """/og/card/<id>.jpg -> (200, jpeg, 'image/jpeg', headers) or 404."""
    m = re.match(r"^/og/card/((?:h-[0-9a-f]{6,40})|(?:[0-9a-f]{16}))\.jpg$", (path or "").split("?", 1)[0])
    if not m: return 404, {"error": "not found"}
    b = get(m.group(1))
    if not b: return 404, {"error": "not found"}
    return 200, b, "image/jpeg", {"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"}
