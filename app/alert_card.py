#!/usr/bin/env python3
"""v6 CRITICAL ALERT social cards for x7 Rank 7+ posts (approved Dec 4 2026, t570u). Pure Pillow + urllib (the scanner has no numpy).

Layout (1200x630, drawn at 2x then Lanczos-downsampled), all text inside x 311-889 so X's 1:1 centre crop (x 285-915) keeps it:
  red CRITICAL ALERT pill (top) - headline (<= 3 words, caps) - 3-row stat block of real, sourced stats - lowercase blackout.network (bottom).
Backgrounds by story context:
  B satellite  : NWS warnings with a polygon - GOES visible (day) / GeoColor (night) + state and county lines + the real NWS polygon + real city labels
  A night globe: every other located story (conflict, crime, crash, quake, outage, ...) - NASA Black Marble on an orthographic globe, hotspot, 3 rings
Anything that cannot be built honestly (no pin, fewer than 3 real stats, a fetch failure) raises CardError; x7 then falls back to the
story's topic-catalog card (the /wire page's default og:image) instead of posting a weak image.
Imagery is public domain (NOAA/NASA via GIBS, IEM tiles of Census boundaries); place names from the GeoNames gazetteer (CC BY 4.0)."""
import base64, io, math, os, re, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps, ImageStat

HERE = os.path.dirname(os.path.abspath(__file__))
W, H, S = 1200, 630, 2
CX, X0, X1 = 600, 311, 889
RED = (235, 33, 26, 255); RED_HI = (255, 82, 70, 255); WHITE = (255, 255, 255, 255); MUTED = (186, 202, 224, 255); HAIR = (255, 255, 255, 46)
UA = "BLACKOUT.NETWORK x7-card/1.0 (hello@blackout.network)"
GIBS3857 = "https://gibs.earthdata.nasa.gov/wms/epsg3857/best/wms.cgi"
GIBS4326 = "https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi"
IEM_TILE = "https://mesonet.agron.iastate.edu/c/tile.py/1.0.0/{layer}/{z}/{x}/{y}.png"
R_EARTH = 6378137.0
LIC_PD = "Public domain (U.S. Government work)"
VERSION = "v6.1"


TILE_WORKERS = int(os.environ.get("X7_TILE_WORKERS", "16") or 16)   # t623u: concurrent boundary-tile fetches per layer


class CardError(Exception):
    pass


_FC = {}


def F(name, px):
    k = (name, int(px))
    if k not in _FC:
        raw = base64.b64decode(open(os.path.join(HERE, "x7_assets", name + ".ttf.b64"), "rb").read())
        _FC[k] = ImageFont.truetype(io.BytesIO(raw), int(px))
    return _FC[k]


def _get(url, timeout=40, opener=None, want_image=True):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with (opener or urllib.request.urlopen)(req, timeout=timeout) as r:
        ct = r.headers.get("Content-Type", ""); b = r.read(25_000_000)
    if want_image and not ct.startswith("image/"): raise CardError(f"not an image ({ct[:40]})")
    return b


# ------------------------------------------------------------------ text
def tw(text, f, tr):
    return (sum(f.getlength(ch) + tr for ch in text) - tr) if text else 0


def tracked(d, x, y, text, f, fill, tr, anchor="l"):
    w = tw(text, f, tr)
    if anchor == "m": x -= w / 2
    elif anchor == "r": x -= w
    for ch in text:
        d.text((x, y), ch, font=f, fill=fill, anchor="ls"); x += f.getlength(ch) + tr
    return w


def _cap(f):
    b = f.getbbox("H"); return b[3] - b[1]


def pill(d):
    px = 29; f = F("InterTight-800", px * S); text = "CRITICAL ALERT"; tr = px * 0.14 * S
    padx, dot, gap = 24 * S, 13 * S, 14 * S
    w = tw(text, f, tr) + 2 * padx + dot + gap
    x0 = CX * S - w / 2; y0, y1 = 30 * S, 82 * S
    d.rounded_rectangle((x0, y0, x0 + w, y1), radius=9 * S, fill=RED)
    cy = (y0 + y1) / 2
    d.ellipse((x0 + padx, cy - dot / 2, x0 + padx + dot, cy + dot / 2), fill=WHITE)
    tracked(d, x0 + padx + dot + gap, cy + _cap(f) / 2, text, f, WHITE, tr)


def headline(d, text, y_base=146, px=70):
    maxw = (X1 - X0 + 20) * S
    while px > 36 and tw(text, F("InterTight-850", px * S), px * -0.01 * S) > maxw: px -= 1
    f = F("InterTight-850", px * S)
    if tw(text, f, px * -0.01 * S) > maxw: raise CardError("headline does not fit")
    tracked(d, CX * S, y_base * S, text, f, WHITE, px * -0.01 * S, anchor="m")
    return px


def _where_variants(val):
    """Shorter forms of a WHERE value, longest first, always whole words and always keeping the state/country tail."""
    out = []
    tail = ""
    m = re.match(r"^(.*?)((?:,\s*[A-Z]{2})|(?:,\s*[A-Za-z .]+))$", val)
    head, tail = (m.group(1), m.group(2)) if m else (val, "")
    parts = [x.strip() for x in head.split(" · ") if x.strip()]
    if len(parts) > 1:
        for k in range(len(parts) - 1, 0, -1):
            more = len(parts) - k
            out.append(" · ".join(parts[:k]) + f" +{more} more" + tail)
    if head.startswith("Near "): out.append(head[5:] + tail)
    words = head.split()
    for k in range(len(words) - 1, 1, -1):
        out.append(" ".join(words[:k]) + tail)
    return out


def stat_rows(d, rows, y0=392, row_h=54, label_w=134):
    lf = F("IBMPlexMono-SemiBold", 27 * S); ltr = 27 * 0.06 * S
    vw = (X1 - X0 - label_w) * S; mins = 36
    for i, (lab, val) in enumerate(rows):
        yt = y0 + i * row_h
        d.line((X0 * S, yt * S, X1 * S, yt * S), fill=HAIR, width=S)
        runs = [(val, WHITE)] if isinstance(val, str) else val
        px = 36
        while px > 28 and sum(F("InterTight-700", px * S).getlength(t) for t, _ in runs) > vw: px -= 1
        vf = F("InterTight-700", px * S)
        if sum(vf.getlength(t) for t, _ in runs) > vw and lab == "WHERE" and isinstance(val, str):
            # R-061: a long place line ('Near Mooringsport, LA' with three parishes, or 'A · B · C Parish, LA') used to fail the whole card ('stat WHERE does not fit',
            # then a catalog fallback). Shorten it at whole-word boundaries instead: fewer ' · ' places with '+N more', else drop the leading 'Near '.
            for alt in _where_variants(val):
                runs = [(alt, WHITE)]
                if sum(vf.getlength(t) for t, _ in runs) <= vw: break
        if sum(vf.getlength(t) for t, _ in runs) > vw: raise CardError(f"stat {lab} does not fit")
        mins = min(mins, px)
        base = (yt + row_h * 0.5) * S + _cap(vf) / 2
        tracked(d, X0 * S, base, lab, lf, MUTED, ltr)
        x = (X0 + label_w) * S
        for t, c in runs:
            d.text((x, base), t, font=vf, fill=c, anchor="ls"); x += vf.getlength(t)
    yb = y0 + len(rows) * row_h
    d.line((X0 * S, yb * S, X1 * S, yb * S), fill=HAIR, width=S)
    return mins


def brand(d, y_base=606):
    px = 30; f = F("InterTight-780", px * S); tr = px * 0.05 * S; text = "blackout.network"
    sq, gap = 11 * S, 12 * S
    x = CX * S - (sq + gap + tw(text, f, tr)) / 2; ym = y_base * S - _cap(f) / 2
    d.rectangle((x, ym - sq / 2, x + sq, ym + sq / 2), fill=(255, 59, 48, 255))
    tracked(d, x + sq + gap, y_base * S, text, f, WHITE, tr)


def _scrim(img):
    """~70% over the top third, 0 -> 88% from 50% to 74% of the height (v6 spec)."""
    col = Image.new("L", (1, H * S))
    for y in range(H * S):
        t = y / (H * S)
        a = 0.70 * max(0.0, 1 - t / 0.34) ** 1.3
        if t > 0.50: a = max(a, 0.88 * min(1.0, (t - 0.50) / 0.24) ** 1.2)
        col.putpixel((0, y), int(255 * a))
    m = col.resize((W * S, H * S))
    return Image.composite(Image.new("RGBA", (W * S, H * S), (0, 3, 6, 255)), img, m)


def compose(bg, head, rows, marks=None):
    """bg: RGBA 2400x1260. marks(d): optional label layer (city names) drawn with the text shadow. -> (PIL RGB 1200x630, info)."""
    if not head or len(head.split()) > 3: raise CardError("headline must be 1-3 words")
    if len(rows) != 3 or any(not (v if isinstance(v, str) else "".join(t for t, _ in v)).strip() for _, v in rows): raise CardError("need 3 real stats")
    img = _scrim(bg.convert("RGBA"))
    txt = Image.new("RGBA", img.size, (0, 0, 0, 0)); d = ImageDraw.Draw(txt)
    if marks: marks(d)
    pill(d); hp = headline(d, head); sp = stat_rows(d, rows); brand(d)
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0)); sh.putalpha(txt.getchannel("A").filter(ImageFilter.GaussianBlur(5 * S)).point(lambda v: int(v * 0.85)))
    img = Image.alpha_composite(Image.alpha_composite(img, sh), txt)
    out = img.convert("RGB").resize((W, H), Image.LANCZOS)
    return out, {"head_px": hp, "stat_min_px": sp}


def jpeg(img, q=92):
    b = io.BytesIO(); img.save(b, "JPEG", quality=q, subsampling=0, optimize=True); return b.getvalue()


# ------------------------------------------------------------------ geometry
def merc(lon, lat):
    lat = max(-85.0, min(85.0, lat))
    return R_EARTH * math.radians(lon), R_EARTH * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def unmerc(x, y):
    return math.degrees(x / R_EARTH), math.degrees(2 * math.atan(math.exp(y / R_EARTH)) - math.pi / 2)


def km(a_lat, a_lon, b_lat, b_lon):
    p1, p2 = math.radians(a_lat), math.radians(b_lat); dl = math.radians(b_lon - a_lon)
    return 6371.0 * math.acos(max(-1.0, min(1.0, math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(dl))))


def inpoly(x, y, ring):
    ins = False; j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]; xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi: ins = not ins
        j = i
    return ins


def _cities_near(lat, lon, radius_km, min_pop=15000):
    try:
        import geo
        G = geo.gaz()
    except Exception:
        return []
    out = []; r = int(radius_km / 100) + 1
    for dy in range(-r, r + 1):
        for dx in range(-r * 2, r * 2 + 1):
            for i in G.grid.get((int(lat // 1) + dy, int(lon // 1) + dx), []):
                c = G.cities[i]
                if (c[6] or 0) < min_pop: continue
                dk = km(lat, lon, c[2], c[3])
                if dk <= radius_km: out.append({"name": c[1] or c[0], "lat": c[2], "lon": c[3], "pop": c[6] or 0, "km": dk, "cc": c[4], "admin": c[5]})
    out.sort(key=lambda c: -c["pop"])
    return out


def _place_labels(d, cands, to_xy, first=None, max_n=4, band=(178, 372), avoid=()):
    """Real gazetteer names; every label box inside x 311-889 and the art band; no overlaps. Returns the names drawn."""
    f = F("InterTight-700", 27 * S); boxes = list(avoid); drawn = []
    seen = set()
    for c in ([first] if first else []) + cands:
        if not c or len(drawn) >= max_n or c["name"] in seen: continue
        p = to_xy(c["lat"], c["lon"])
        if not p: continue
        x, y = p[0] / S, p[1] / S
        wl = f.getlength(c["name"]) / S
        for side in ("r", "l"):
            if side == "r": bx0, bx1 = x + 12, x + 12 + wl
            else: bx0, bx1 = x - 12 - wl, x - 12
            by0, by1 = y - 15, y + 15
            box = (min(bx0, x - 7), by0, max(bx1, x + 7), by1)
            if box[0] < X0 or box[2] > X1 or by0 < band[0] or by1 > band[1]: continue
            chk = boxes[len(avoid):] if (first is not None and c is first) else boxes
            if any(not (box[2] + 10 < b[0] or box[0] - 10 > b[2] or box[3] + 6 < b[1] or box[1] - 6 > b[3]) for b in chk): continue
            boxes.append(box); seen.add(c["name"]); drawn.append(c["name"])
            d.ellipse(((x - 6) * S, (y - 6) * S, (x + 6) * S, (y + 6) * S), fill=WHITE, outline=(0, 0, 0, 200), width=2 * S)
            d.text(((bx0 if side == "r" else bx1) * S, (y + 9) * S), c["name"], font=f, fill=WHITE, anchor="ls" if side == "r" else "rs")
            break
    return drawn


# ------------------------------------------------------------------ B: satellite + NWS polygon
def _wms3857(layer, bbox, fmt, when=None, transparent=False):
    q = {"SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": "1.3.0", "LAYERS": layer, "CRS": "EPSG:3857", "STYLES": "",
         "BBOX": ",".join(f"{v:.1f}" for v in bbox), "WIDTH": str(W * S), "HEIGHT": str(H * S), "FORMAT": fmt}
    if transparent: q["TRANSPARENT"] = "TRUE"
    if when: q["TIME"] = when.strftime("%Y-%m-%dT%H:%M:%SZ")
    return GIBS3857 + "?" + urllib.parse.urlencode(q)


def _xyz(layer, bbox, opener=None):
    """Mosaic of IEM tile-cache boundaries (usstates / uscounties) cropped to the Mercator bbox, as an RGBA 2400x1260 layer."""
    x0, y0, x1, y1 = bbox
    mpp = (x1 - x0) / (W * S)
    z = max(3, min(9, int(math.log2(2 * math.pi * R_EARTH / 256 / mpp))))
    n = 2 ** z; ts = 2 * math.pi * R_EARTH / n
    tx0 = int((x0 + math.pi * R_EARTH) // ts); tx1 = int((x1 + math.pi * R_EARTH) // ts)
    ty0 = int((math.pi * R_EARTH - y1) // ts); ty1 = int((math.pi * R_EARTH - y0) // ts)
    if (tx1 - tx0 + 1) * (ty1 - ty0 + 1) > 80: raise CardError("too many tiles")
    mos = Image.new("RGBA", ((tx1 - tx0 + 1) * 256, (ty1 - ty0 + 1) * 256), (0, 0, 0, 0))
    # t623u (Dec 5 2026): the 40-70 tiles used to be fetched one at a time, each on a fresh TLS handshake (~14 s of a 17 s card render).
    # They are independent: fetch them concurrently (a missing tile stays transparent, exactly as before).
    coords = [(tx, ty) for tx in range(tx0, tx1 + 1) for ty in range(ty0, ty1 + 1)]

    def _tile(xy):
        tx, ty = xy
        try:
            return xy, Image.open(io.BytesIO(_get(IEM_TILE.format(layer=layer, z=z, x=tx % n, y=ty), timeout=12, opener=opener))).convert("RGBA")
        except Exception:
            return xy, None
    with ThreadPoolExecutor(max_workers=min(TILE_WORKERS, max(1, len(coords))), thread_name_prefix="card-tile") as ex:
        for (tx, ty), t in ex.map(_tile, coords):
            if t is not None: mos.paste(t, ((tx - tx0) * 256, (ty - ty0) * 256))
    ox = tx0 * ts - math.pi * R_EARTH; oy = math.pi * R_EARTH - ty0 * ts
    k = 256 / ts
    crop = mos.crop((int((x0 - ox) * k), int((oy - y1) * k), int((x1 - ox) * k), int((oy - y0) * k)))
    return crop.resize((W * S, H * S), Image.LANCZOS)


def _lines(layer_img, alpha, width_px=0):
    a = layer_img.getchannel("A")
    if width_px: a = a.filter(ImageFilter.MaxFilter(width_px))
    out = Image.new("RGBA", layer_img.size, (255, 255, 255, 0)); out.putalpha(a.point(lambda v: int(v * alpha)))
    return out


def _sun_up(lat, lon, when):
    try:
        import x7_image as XI
        return XI.sun_elev(lat, lon, when) >= 8
    except Exception:
        return 6 <= (when.hour + lon / 15) % 24 <= 18


def bg_satellite(ring, when_utc=None, first_city=None, opener=None):
    when_utc = when_utc or datetime.now(timezone.utc)
    xs, ys = zip(*(merc(lo, la) for lo, la in ring))
    mpp = max(450.0, min(1800.0, max((max(xs) - min(xs)) / (W * 0.24), (max(ys) - min(ys)) / 140.0)))
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    x0 = cx - W * mpp * 0.5; y1 = cy + H * mpp * 0.40
    bbox = (x0, y1 - H * mpp, x0 + W * mpp, y1)
    clon, clat = unmerc(cx, cy)
    west = clon < -112 or clat > 52
    sat = "GOES-West" if west else "GOES-East"
    day = _sun_up(clat, clon, when_utc)
    layers = ([f"{sat}_ABI_Band2_Red_Visible_1km"] if day else []) + [f"{sat}_ABI_GeoColor"]
    base = None; srcs = []; last = ""
    # t623u: the county / state boundary tiles do not depend on the satellite frame: fetch them while the frame downloads
    bx = ThreadPoolExecutor(max_workers=2, thread_name_prefix="card-bnd")
    cty_f = bx.submit(_xyz, "uscounties", bbox, opener); sta_f = bx.submit(_xyz, "usstates", bbox, opener)
    bx.shutdown(wait=False)
    for layer in layers:
        for back in (10, 20, 30, 45, 60, 90):
            t = datetime.fromtimestamp(when_utc.timestamp() - back * 60 - when_utc.timestamp() % 600, timezone.utc)
            url = _wms3857(layer, bbox, "image/jpeg", t)
            try:
                im = Image.open(io.BytesIO(_get(url, opener=opener))).convert("RGB")
            except Exception as ex:
                last = str(ex)[:80]; continue
            st = ImageStat.Stat(im.convert("L"))
            if st.stddev[0] < 8 or st.mean[0] < 6: last = "blank"; continue
            base = im; srcs.append({"what": f"NOAA/NASA {sat} ABI ({'visible' if 'Visible' in layer else 'GeoColor'}) via NASA GIBS", "license": LIC_PD, "url": url,
                                    "time": t.strftime("%Y-%m-%dT%H:%M:%SZ")})
            break
        if base: break
    if base is None: raise CardError("satellite unavailable: " + last)
    if "Visible" in srcs[0]["what"]:
        g = ImageEnhance.Contrast(base.convert("L")).enhance(1.12)
        img = Image.merge("RGB", [g.point(lambda v, a=a, b=b: int(a + (b - a) * (v / 255) ** 1.15)) for a, b in ((6, 226), (10, 232), (18, 242))])
        img = ImageEnhance.Brightness(img).enhance(0.86)
    else:
        img = ImageEnhance.Brightness(ImageEnhance.Color(base).enhance(0.75)).enhance(0.9)
    img = img.resize((W * S, H * S), Image.LANCZOS).convert("RGBA")
    try:
        img = Image.alpha_composite(img, _lines(cty_f.result(), 0.22))
        img = Image.alpha_composite(img, _lines(sta_f.result(), 0.62, 3))
        srcs.append({"what": "U.S. Census state and county boundaries (IEM tile cache)", "license": LIC_PD, "url": "https://mesonet.agron.iastate.edu/", "time": ""})
    except Exception:
        pass
    k = 1 / mpp * S
    pp = [((merc(lo, la)[0] - bbox[0]) * k, (bbox[3] - merc(lo, la)[1]) * k) for lo, la in ring]
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0)); gd = ImageDraw.Draw(glow)
    gd.line(pp + [pp[0]], fill=(255, 40, 30, 200), width=10 * S, joint="curve")
    img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(10 * S)))
    lay = Image.new("RGBA", img.size, (0, 0, 0, 0)); ld = ImageDraw.Draw(lay)
    ld.polygon(pp, fill=(255, 92, 80, 105)); ld.line(pp + [pp[0]], fill=(235, 33, 26, 255), width=4 * S, joint="curve")
    img = Image.alpha_composite(img, lay)
    srcs.append({"what": "National Weather Service warning polygon", "license": LIC_PD, "url": "", "time": ""})

    def to_xy(la, lo):
        x, y = merc(lo, la); return ((x - bbox[0]) * k, (bbox[3] - y) * k)
    ccl, ccy = unmerc(cx, cy)
    cands = [c for c in _cities_near(ccy, ccl, mpp * W / 1000 * 0.6, 8000) if c["cc"] == "US"]
    cands = sorted(cands, key=lambda c: -(c["pop"] / (1 + c["km"] / 40)))

    pb = [min(p[0] for p in pp) / S - 4, min(p[1] for p in pp) / S - 4, max(p[0] for p in pp) / S + 4, max(p[1] for p in pp) / S + 4]

    def marks(d):
        return _place_labels(d, [c for c in cands if not inpoly(c["lon"], c["lat"], ring)], to_xy, first=first_city, avoid=[pb])
    return img, marks, {"layout": "B_satellite", "mpp": round(mpp), "day": day, "sources": srcs}


# ------------------------------------------------------------------ A: night globe
def _dark_earth(img):
    """True when the earth under the card's text band is nearly black (mean luma of the visible globe, mid frame)."""
    g = img.convert("L").resize((W // 8, H // 8))
    box = g.crop((W // 8 // 6, 18, W // 8 * 5 // 6, 64))
    return ImageStat.Stat(box).mean[0] < 17.0


def _wms4326_layer(layer, lon0, lat0, lon1, lat1, w, h, opener=None):
    q = {"SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": "1.1.1", "LAYERS": layer, "SRS": "EPSG:4326", "STYLES": "",
         "BBOX": f"{lon0:.4f},{lat0:.4f},{lon1:.4f},{lat1:.4f}", "WIDTH": str(int(w)), "HEIGHT": str(int(h)), "FORMAT": "image/jpeg"}
    url = GIBS4326 + "?" + urllib.parse.urlencode(q)
    return Image.open(io.BytesIO(_get(url, timeout=60, opener=opener))).convert("RGB"), url


def _wms4326_bm(lon0, lat0, lon1, lat1, w, h, opener=None):
    q = {"SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": "1.1.1", "LAYERS": "VIIRS_Black_Marble", "SRS": "EPSG:4326", "STYLES": "",
         "BBOX": f"{lon0:.4f},{lat0:.4f},{lon1:.4f},{lat1:.4f}", "WIDTH": str(int(w)), "HEIGHT": str(int(h)), "FORMAT": "image/jpeg"}
    url = GIBS4326 + "?" + urllib.parse.urlencode(q)
    return Image.open(io.BytesIO(_get(url, timeout=60, opener=opener))).convert("RGB"), url


class Globe:
    """Orthographic globe of radius R (2x px) whose disk centre sits below the frame, so the target appears near the upper limb (v6 look)."""
    def __init__(self, lat_t, lon_t, R1=1450, top=96, ty=262):
        self.R = R1 * S; self.cx = CX * S; self.cy = (top + R1) * S
        self.lon0 = lon_t
        self.lat0 = lat_t - math.degrees(math.asin(max(-1.0, min(1.0, (self.cy - ty * S) / self.R))))
        self.s0, self.c0 = math.sin(math.radians(self.lat0)), math.cos(math.radians(self.lat0))

    def fwd(self, lat, lon):
        p = math.radians(lat); dl = math.radians(((lon - self.lon0 + 180) % 360) - 180)
        cosc = self.s0 * math.sin(p) + self.c0 * math.cos(p) * math.cos(dl)
        if cosc < 0: return None
        x = math.cos(p) * math.sin(dl); y = self.c0 * math.sin(p) - self.s0 * math.cos(p) * math.cos(dl)
        return (self.cx + self.R * x, self.cy - self.R * y)

    def inv(self, X, Y, clamp=True):
        x = (X - self.cx) / self.R; y = (self.cy - Y) / self.R; rho = math.hypot(x, y)
        if rho > 0.9995:
            if not clamp: return None
            x, y, rho = x * 0.9995 / rho, y * 0.9995 / rho, 0.9995
        if rho < 1e-9: return self.lat0, self.lon0
        c = math.asin(rho); sc, cc = math.sin(c), math.cos(c)
        lat = math.degrees(math.asin(cc * self.s0 + y * sc * self.c0 / rho))
        lon = self.lon0 + math.degrees(math.atan2(x * sc, rho * cc * self.c0 - y * sc * self.s0))
        return lat, ((lon - self.lon0 + 180) % 360) - 180 + self.lon0


def _mesh(gl, tex_box, tex_size, step=24):
    lon0, lat0, lon1, lat1 = tex_box; tw_, th_ = tex_size
    fx = tw_ / (lon1 - lon0); fy = th_ / (lat1 - lat0)
    grid = {}
    for j in range(0, H * S + step, step):
        for i in range(0, W * S + step, step):
            ll = gl.inv(i, j)
            grid[(i, j)] = ((ll[1] - lon0) * fx, (lat1 - ll[0]) * fy)
    m = []
    for j in range(0, H * S, step):
        for i in range(0, W * S, step):
            a, b, c, d = grid[(i, j)], grid[(i, j + step)], grid[(i + step, j + step)], grid[(i + step, j)]
            m.append(((i, j, i + step, j + step), (a[0], a[1], b[0], b[1], c[0], c[1], d[0], d[1])))
    return m


def bg_globe(lat, lon, opener=None, rings_km=None):
    gl = Globe(lat, lon)
    # what the frame sees
    lats, lons = [], []
    for j in range(0, H * S + 1, 60):
        for i in range(0, W * S + 1, 60):
            ll = gl.inv(i, j, clamp=False)
            if ll: lats.append(ll[0]); lons.append(ll[1])
    if not lats: raise CardError("globe sees nothing")
    wide = (max(-180.0 + 1e-6, min(lons) - 1), max(-89.9, min(lats) - 1), min(180.0, max(lons) + 1), min(89.9, max(lats) + 1))
    if wide[2] - wide[0] < 2 or max(lons) > 180 or min(lons) < -180:     # dateline: shift into a continuous box
        wide = (min(lons) - 1, wide[1], max(lons) + 1, wide[3])
    srcs = []
    tw0 = 2400; th0 = max(256, int(tw0 * (wide[3] - wide[1]) / (wide[2] - wide[0])))
    tex, u = _wms4326_bm(*wide, tw0, min(th0, 2400), opener); srcs.append(u)
    tex = tex.resize((tw0, th0)) if tex.size != (tw0, th0) else tex
    img = tex.transform((W * S, H * S), Image.MESH, _mesh(gl, wide, (tw0, th0)), Image.BICUBIC)
    # detail texture around the target (~90 px/deg)
    det = (lon - 22, max(-89.9, lat - 13), lon + 22, min(89.9, lat + 15))
    try:
        dtex, u2 = _wms4326_bm(*det, 3960, int(3960 * (det[3] - det[1]) / (det[2] - det[0])), opener); srcs.append(u2)
        dimg = dtex.transform((W * S, H * S), Image.MESH, _mesh(gl, det, dtex.size), Image.BICUBIC)
        dm = Image.new("L", dtex.size, 255).transform((W * S, H * S), Image.MESH, _mesh(gl, det, dtex.size), Image.BILINEAR)
        dm = dm.filter(ImageFilter.MinFilter(9)).filter(ImageFilter.GaussianBlur(24))
        img = Image.composite(dimg, img, dm)
    except Exception:
        pass
    # Dec 5 2026 (t602u): over a dark region (Australia, the Sahara, open ocean) Black Marble is nearly empty, the card's bottom scrim then leaves a flat
    # dark strip (the gate's letterbox check) and the globe shows nothing. Add real terrain: NASA Blue Marble shaded relief (public domain), cooled and dimmed.
    srcs_relief = []
    try:
        if _dark_earth(img):
            rel, ur = _wms4326_layer("BlueMarble_ShadedRelief_Bathymetry", *wide, 1800, min(max(256, int(1800 * (wide[3] - wide[1]) / (wide[2] - wide[0]))), 1800), opener)
            rel = rel.resize((tw0, th0)) if rel.size != (tw0, th0) else rel
            rimg = rel.transform((W * S, H * S), Image.MESH, _mesh(gl, wide, (tw0, th0)), Image.BICUBIC).convert("L")
            terrain = ImageOps.colorize(rimg.point(lambda v: int(v * 0.34)), (0, 0, 0), (96, 128, 150))
            img = ImageChops.screen(img, terrain); srcs_relief.append(ur)
    except Exception:
        pass
    # grade: tame the lights, cool the dark, limb darkening, atmosphere, space
    img = img.point(lambda v: int(255 * min(1.0, (v / 255) ** 1.25 * 1.05)))
    sm = Image.new("L", (W // 10, H // 10))
    for y in range(H // 10):
        for x in range(W // 10):
            X, Y = x * 10 * S + 5 * S, y * 10 * S + 5 * S
            rho = math.hypot((X - gl.cx) / gl.R, (gl.cy - Y) / gl.R)
            sm.putpixel((x, y), int(255 * (0.30 + 0.70 * max(0.0, 1 - rho * rho) ** 0.35)) if rho < 1 else 0)
    shade = sm.resize((W * S, H * S), Image.BILINEAR)
    img = ImageChops.multiply(img, Image.merge("RGB", [shade, shade, shade]))
    img = ImageChops.add(img, Image.new("RGB", img.size, (4, 9, 22)))
    disk = Image.new("L", (W * S, H * S), 0)
    ImageDraw.Draw(disk).ellipse((gl.cx - gl.R, gl.cy - gl.R, gl.cx + gl.R, gl.cy + gl.R), fill=255)
    disk = disk.filter(ImageFilter.GaussianBlur(1.5 * S))
    space = Image.new("RGB", img.size, (2, 4, 12))
    img = Image.composite(img, space, disk).convert("RGBA")
    atm = Image.new("RGBA", img.size, (0, 0, 0, 0)); ad = ImageDraw.Draw(atm)
    for wdt, a, blur in ((6, 230, 6), (22, 120, 26), (60, 60, 60)):
        lay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(lay).ellipse((gl.cx - gl.R, gl.cy - gl.R, gl.cx + gl.R, gl.cy + gl.R), outline=(70, 140, 255, a), width=wdt * S)
        atm = Image.alpha_composite(atm, lay.filter(ImageFilter.GaussianBlur(blur * S)))
    img = Image.alpha_composite(img, atm)
    # hotspot + 3 rings (great circles projected)
    p = gl.fwd(lat, lon)
    rk = rings_km or (80, 200, 340)
    hot = Image.new("RGBA", img.size, (0, 0, 0, 0)); hd = ImageDraw.Draw(hot)
    for r, a in ((rk[2] * 1.2, 70), (rk[1], 110), (rk[0] * 0.8, 170)):
        pts = []
        for b in range(0, 361, 6):
            la2, lo2 = _dest(lat, lon, b, r); q = gl.fwd(la2, lo2)
            if q: pts.append(q)
        if len(pts) > 3: hd.polygon(pts, fill=(255, 50, 40, a // 3))
    hot = hot.filter(ImageFilter.GaussianBlur(26 * S))
    img = Image.alpha_composite(img, hot)
    rl = Image.new("RGBA", img.size, (0, 0, 0, 0)); rd = ImageDraw.Draw(rl)
    for r, wd, a in ((rk[0], 5, 230), (rk[1], 4, 160), (rk[2], 3, 95)):
        pts = []
        for b in range(0, 361, 4):
            la2, lo2 = _dest(lat, lon, b, r); q = gl.fwd(la2, lo2)
            if q: pts.append(q)
        if len(pts) > 3: rd.line(pts + [pts[0]], fill=(255, 70, 60, a), width=wd * S, joint="curve")
    rl2 = rl.filter(ImageFilter.GaussianBlur(4 * S))
    img = Image.alpha_composite(Image.alpha_composite(img, rl2), rl)
    cands = _cities_near(lat, lon, 900, 150000)
    near = _cities_near(lat, lon, 45, 20000)
    first = near[0] if near else None
    avoid = [(p[0] / S - 12, p[1] / S - 12, p[0] / S + 12, p[1] / S + 12)] if p else []

    def marks(d):
        return _place_labels(d, [c for c in cands if c is not first], lambda la, lo: gl.fwd(la, lo), first=first, avoid=avoid)
    return img, marks, {"layout": "A_globe", "sources": [{"what": "NASA VIIRS Black Marble via NASA GIBS", "license": LIC_PD, "url": u, "time": "static"} for u in srcs] +
                          [{"what": "NASA Blue Marble shaded relief via NASA GIBS", "license": LIC_PD, "url": u, "time": "static"} for u in srcs_relief]}


def _dest(lat, lon, brg, dist_km):
    d = dist_km / 6371.0; b = math.radians(brg); p1 = math.radians(lat); l1 = math.radians(lon)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), math.degrees(l2)


# ------------------------------------------------------------------ stats (real, sourced; omitted rather than guessed)
ET = timezone(timedelta(hours=-5))
_US = None


def _et(ts):
    d = datetime.fromtimestamp(ts, timezone.utc).astimezone(ET)
    return d.strftime("%b %-d · %-I:%M %p ET")


def nws_rows(pk, city=None, st_full=""):
    rows = []
    t0, t1, tz = pk.get("t0") or "", pk.get("t1") or "", pk.get("tz") or ""
    if t1:
        a, b = _hm(t0), _hm(t1)
        if a[-2:] == b[-2:]: a = a[:-3]
        rows.append(("WHEN", f"{a}–{b} {tz} · active" if t0 else f"Until {b} {tz}"))
    st = (pk.get("states") or [""])[0]
    cs = [c for c in (pk.get("counties") or []) if c]
    unit = "Parish" if st == "LA" else "Co."
    if city: where = f"Near {city['name']}, {st}"
    elif 1 <= len(cs) <= 3: where = " · ".join(cs) + f" {unit}, {st}"
    elif cs: where = f"{cs[0]} + {len(cs) - 1} more {'parishes' if st == 'LA' else 'counties'}, {st}"
    else: where = st_full or st
    if where: rows.append(("WHERE", where))
    third = None
    ev = pk.get("event") or ""
    if pk.get("dir") and pk.get("speed") and re.match(r"Tornado|Severe", ev):
        how = "confirmed" if pk.get("observed") else "radar-indicated"
        third = ("STORM", f"{pk['dir']} {pk['speed']} mph · {how}")
    if pk.get("hail") or pk.get("gust"):
        bits = []
        if pk.get("hail"): bits.append(re.sub(r"\s+size\s+hail", "-size hail", pk["hail"], flags=re.I).capitalize())
        if pk.get("gust"): bits.append(f"{pk['gust']} mph gusts")
        if third is None: third = ("HAZARD", " · ".join(bits))
    if third is None and pk.get("hazard"):
        hz = re.sub(r"\s+", " ", pk["hazard"]).strip().rstrip(".")
        if 3 < len(hz) <= 44: third = ("HAZARD", hz[0].upper() + hz[1:])
    if third: rows.append(third)
    return rows


def _hm(t):
    m = re.match(r"(\d{1,2})(\d{2})?:?(\d{2})?\s*([AP]M)", t or "")
    if not m: return t
    hh = m.group(1); mm = m.group(3) or m.group(2) or "00"
    return f"{int(hh)}:{mm} {m.group(4)}"


TOLL = re.compile(r"\b(\d[\d,]*|two|three|four|five|six|seven|eight|nine|ten|dozens|hundreds)\s+(?:people\s+|others\s+)?(killed|dead|deaths|died|injured|wounded|hurt|missing)\b", re.I)
TOLL_V = re.compile(r"\b(kills?|killing|injur(?:es|ing)|wound(?:s|ing))\s+(?:at least\s+)?(\d[\d,]*)\b", re.I)


def wire_rows(it, ts=None):
    """WHEN (first seen, ET), WHERE (the story's place), and one hard number from the story's own text (toll / magnitude / depth)."""
    rows = []
    if ts: rows.append(("WHEN", _et(ts) + " · reported"))
    loc = re.sub(r"\s+", " ", str(it.get("loc") or "")).strip(" ,")
    if len(loc) > 28 and loc.count(",") >= 2:      # 'Sydney, New South Wales, Australia' does not fit the stat column: keep the place and the country
        pp = [x.strip() for x in loc.split(",") if x.strip()]; loc = f"{pp[0]}, {pp[-1]}"
    if loc: rows.append(("WHERE", loc[:44]))
    txt = " ".join(str(it.get(k) or "") for k in ("h", "d", "s"))
    if it.get("k") == "quake" or re.search(r"\bM\s?\d\.\d\b.*earthquake|earthquake.*\bM\s?\d\.\d", txt, re.I):
        dm = re.search(r"depth of (\d+(?:\.\d+)?) ?km", txt, re.I)
        if dm: rows.append(("DEPTH", f"{float(dm.group(1)):g} km"))
    if len(rows) < 3:
        tolls = []
        for m in TOLL.finditer(txt):
            n, w = m.group(1), m.group(2).lower()
            w = {"dead": "killed", "deaths": "killed", "died": "killed", "hurt": "injured", "wounded": "wounded"}.get(w, w)
            s = f"{n} {w}"
            if not any(w in t for t in tolls): tolls.append(s)
        for m in TOLL_V.finditer(txt):
            w = "killed" if m.group(1).lower().startswith("kill") else "injured" if m.group(1).lower().startswith("injur") else "wounded"
            if not any(w in t for t in tolls): tolls.append(f"{m.group(2)} {w}")
        if tolls:
            runs = [(tolls[0], RED_HI)] + [(" · " + t, WHITE) for t in tolls[1:2]]
            rows.append(("TOLL", runs))
    if len(rows) < 3:        # a story with no toll / magnitude still gets the v6 card: the third row is the Wire's own rank (0-10), a real field, never a guess
        try: r = int(it.get("r") or 0)
        except (TypeError, ValueError): r = 0
        if r >= 7: rows.append(("RANK", [(f"{r} of 10 · critical", RED_HI)]))
    return rows[:3]


HEAD_RULES = [
    (r"\bmissile", "MISSILE STRIKE"), (r"\bdrone (?:strike|attack)", "DRONE STRIKE"), (r"\bair ?strikes?\b", "AIRSTRIKES"),
    (r"\b(?:explosion|blast|bomb)", "DEADLY BLAST"), (r"\bmass shooting", "MASS SHOOTING"), (r"\bshooting|\bgunman|\bshot\b", "SHOOTING"),
    (r"\bplane crash|\baircraft|\bjet crash|\bhelicopter", "AIR CRASH"), (r"\btrain\b.*\b(?:crash|derail)", "TRAIN CRASH"),
    (r"\b(?:bus|car|vehicle|truck)\b.*\bcrash", "DEADLY CRASH"), (r"\bstabbing", "STABBING ATTACK"), (r"\bhostage", "HOSTAGE CRISIS"),
    (r"\bprotest|\bclashes|\briot", "CLASHES"), (r"\bpower outage|\bblackout|\bwithout power", "POWER OUTAGES"), (r"\bwildfire|\bbrush fire", "WILDFIRE"),
    (r"\bfire\b", "MAJOR FIRE"), (r"\bvolcan|\beruption", "ERUPTION"), (r"\btsunami", "TSUNAMI ALERT"), (r"\boutbreak|\bebola|\bcholera", "OUTBREAK"),
    (r"\bransomware|\bhack|\bbreach", "CYBER ATTACK"), (r"\bflood", "FLOODING"), (r"\bterror", "TERROR ATTACK"), (r"\battack", "ATTACK"),
]
KIND_HEAD = {"conflict": "CONFLICT ALERT", "crime": "CRIME ALERT", "wreck": "MAJOR CRASH", "infra": "INFRASTRUCTURE", "hazard": "HAZARD ALERT",
             "disease": "HEALTH ALERT", "cyber": "CYBER ATTACK", "unrest": "UNREST", "weather": "SEVERE WEATHER", "space": "SPACE WEATHER", "uap": "UAP REPORT"}


def wire_head(it):
    h = str(it.get("h") or "")
    m = re.search(r"\bM\s?(\d\.\d)\b", h)
    if (it.get("k") == "quake" or re.search(r"earthquake", h, re.I)) and m: return f"M{m.group(1)} EARTHQUAKE"
    for rx, head in HEAD_RULES:
        if re.search(rx, h, re.I): return head
    return KIND_HEAD.get(it.get("k"), "MAJOR ALERT")


# ------------------------------------------------------------------ entry points
def card_nws(pk, city=None, when_utc=None, st_full="", opener=None):
    if not pk.get("ring"): raise CardError("no polygon")
    rows = nws_rows(pk, city, st_full)
    if len(rows) < 3: raise CardError(f"only {len(rows)} real stats")
    ev = pk["event"].upper()
    if pk.get("emergency"): ev = "TORNADO EMERGENCY" if ev.startswith("TORNADO") else "FLASH FLOOD EMERGENCY"
    ev = ev.replace("SEVERE THUNDERSTORM", "SEVERE T-STORM")
    bg, marks, meta = bg_satellite(pk["ring"], when_utc, city, opener)
    img, info = compose(bg, ev, rows, marks)
    return _finish(img, ev, rows, meta, info)


def card_wire(it, ts=None, opener=None):
    if it.get("lat") is None or it.get("lon") is None: raise CardError("no pin")
    rows = wire_rows(it, ts)
    if len(rows) < 3: raise CardError(f"only {len(rows)} real stats")
    head = wire_head(it)
    bg, marks, meta = bg_globe(float(it["lat"]), float(it["lon"]), opener)
    img, info = compose(bg, head, rows, marks)
    return _finish(img, head, rows, meta, info)


def _finish(img, head, rows, meta, info):
    b = jpeg(img)
    flat = [(l, v if isinstance(v, str) else "".join(t for t, _ in v)) for l, v in rows]
    meta = dict(meta, kind="alert_card", card=VERSION, headline=head, stats=flat, bytes=len(b), w=W, h=H, **info)
    return b, meta


VISION_SYS = ("You are the art director for BLACKOUT.NETWORK's X critical-alert cards. Judge the attached 1200x630 card. It is SUPPOSED to carry text: a red "
              "CRITICAL ALERT pill, a short caps headline, a 3-row stat block, and a lowercase 'blackout.network' wordmark at the bottom. Reply with JSON only: "
              '{"score": 0-10 (overall design quality: legible, strong deliberate colours, not muddy, background clearly shows a real place/map), '
              '"legible": bool, "text_cut_off": bool, "muddy": bool, "lowercase_b_logo": bool (a standalone lowercase letter b used as a logo), '
              '"watermark": bool (any third-party watermark or stock mark), "credit_text": bool (third-party credit text such as NOAA, NEXRAD, GOES, Getty), '
              '"matches_story": bool, "notes": "<=20 words"}')


def vision_ok(v, min_score=7.0):
    """The card QA verdict: >= 7/10 and no hard flag."""
    if not isinstance(v, dict): return False, ["no vision verdict"]
    why = []
    try: sc = float(v.get("score"))
    except Exception: sc = 0.0
    if sc < min_score: why.append(f"card score {sc:g}/10 < {min_score:g}")
    for k in ("text_cut_off", "muddy", "lowercase_b_logo", "watermark", "credit_text"):
        if v.get(k) is True: why.append(k)
    if v.get("legible") is False: why.append("not legible")
    if v.get("matches_story") is False: why.append("does not match story")
    return (not why), why
