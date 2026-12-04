#!/usr/bin/env python3
"""Rank 7+ X post images (Dec 4 2026, t459u-t461u, approved sample of Dec 4 2026).

Free, public-domain imagery only, never a news photo:
  * NOAA NEXRAD composite reflectivity (Iowa Environmental Mesonet WMS-T archive, time-matched to the warning)
  * NOAA/NASA GOES-East ABI GeoColor via NASA GIBS (current clouds; city lights at night)
  * NASA VIIRS Black Marble via NASA GIBS (city lights reference layer at night, located map cards)
  * the NWS warning polygon from the alert itself
Output: 1200x675 JPEG (16:9), small dark gradient, BLACKOUT.NETWORK wordmark, all text inside the middle 80% of the height (X crops).

compose_alert(...) -> (jpeg bytes, meta) for a warning with a polygon; compose_mapcard(...) for a located story without one.
meta carries every source URL + license + the programmatic checks (radar echo inside the polygon, frame age, blank-image test) that
x7_poster's scoring reads. Pure Pillow + urllib; every fetch has a timeout; nothing here posts or writes outside a temp dir."""
import base64, io, math, os, time, urllib.parse, urllib.request
from datetime import datetime, timezone

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageStat

HERE = os.path.dirname(os.path.abspath(__file__))
W, H, S = 1200, 675, 2                      # output size; S = supersample factor for drawing
UA = "BLACKOUT.NETWORK x7-image/1.0 (hello@blackout.network)"
GIBS = "https://gibs.earthdata.nasa.gov/wms/epsg3857/best/wms.cgi"
IEM = "https://mesonet.agron.iastate.edu/cgi-bin/wms/nexrad/n0q-t.cgi"
R_EARTH = 6378137.0
LIC_PD = "Public domain (U.S. Government work)"
CREDIT_RADAR = ("NOAA NEXRAD composite reflectivity (via Iowa Environmental Mesonet)", LIC_PD)
CREDIT_GOES = ("NOAA/NASA GOES-East ABI GeoColor (via NASA GIBS)", LIC_PD)
CREDIT_BM = ("NASA VIIRS Black Marble (via NASA GIBS)", LIC_PD)
CREDIT_NWS = ("National Weather Service warning polygon", LIC_PD)
_FONT = {}


def font(px):
    if px not in _FONT:
        try:
            raw = base64.b64decode(open(os.path.join(HERE, "x7_assets", "IBMPlexMono-Bold.ttf.b64"), "rb").read())
            _FONT[px] = ImageFont.truetype(io.BytesIO(raw), px)
        except Exception:
            try: _FONT[px] = ImageFont.truetype(os.path.join(HERE, "static", "newsletter", "fonts", "Inter-Bold.ttf"), px)
            except Exception: _FONT[px] = ImageFont.load_default()
    return _FONT[px]


# ------------------------------------------------------------------ geometry
def merc(lon, lat):
    lat = max(-85.0, min(85.0, lat))
    return R_EARTH * math.radians(lon), R_EARTH * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def frame_for(points, min_mpp=330.0, max_mpp=1500.0, frac=0.22, cx_at=0.56, cy_at=0.46):
    """Web-Mercator bbox (x0, y0, x1, y1) and metres-per-pixel so the polygon spans about `frac` of the width, centred a little right of
    the middle (room for the warning tag on the left) and a little above the middle."""
    xs, ys = zip(*(merc(lo, la) for lo, la in points))
    span = max(max(xs) - min(xs), (max(ys) - min(ys)) * W / H, 1.0)
    mpp = max(min_mpp, min(max_mpp, span / (W * frac)))
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    x0 = cx - W * mpp * cx_at; y1 = cy + H * mpp * cy_at
    return (x0, y1 - H * mpp, x0 + W * mpp, y1), mpp


def to_px(bbox, lon, lat, s=S):
    x, y = merc(lon, lat)
    return ((x - bbox[0]) / (bbox[2] - bbox[0]) * W * s, (bbox[3] - y) / (bbox[3] - bbox[1]) * H * s)


def inpoly(x, y, ring):
    ins = False; j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]; xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi: ins = not ins
        j = i
    return ins


def sun_elev(lat, lon, when_utc):
    """Solar elevation in degrees (NOAA short formula; good to about a degree)."""
    d = when_utc.timetuple().tm_yday; hr = when_utc.hour + when_utc.minute / 60
    g = 2 * math.pi / 365 * (d - 1 + (hr - 12) / 24)
    decl = 0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    ha = math.radians(((hr * 60 + eqt + 4 * lon) / 4) - 180)
    la = math.radians(lat)
    return math.degrees(math.asin(math.sin(la) * math.sin(decl) + math.cos(la) * math.cos(decl) * math.cos(ha)))


# ------------------------------------------------------------------ fetchers (public, no key)
def _get(url, timeout=45, opener=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with (opener or urllib.request.urlopen)(req, timeout=timeout) as r:
        ct = r.headers.get("Content-Type", ""); b = r.read(12_000_000)
    if not ct.startswith("image/"): raise RuntimeError(f"not an image ({ct[:40]})")
    return b


def wms_url(base, layer, bbox, fmt, when=None, transparent=False, srs_key="CRS", version="1.3.0"):
    q = {"SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": version, "LAYERS": layer, srs_key: "EPSG:3857",
         "BBOX": ",".join(f"{v:.1f}" for v in bbox), "WIDTH": str(W * S), "HEIGHT": str(H * S), "FORMAT": fmt}
    if transparent: q["TRANSPARENT"] = "TRUE"
    if when: q["TIME"] = when.strftime("%Y-%m-%dT%H:%M:%SZ")
    return base + "?" + urllib.parse.urlencode(q)


def radar_frame(when_utc):
    """Latest 5-minute NEXRAD composite at or before `when` that IEM has had 6 minutes to build."""
    t = min(when_utc.timestamp(), time.time() - 360)
    t -= t % 300
    return datetime.fromtimestamp(t, timezone.utc)


def fetch_radar(bbox, when_utc, opener=None):
    fr = radar_frame(when_utc)
    url = wms_url(IEM, "nexrad-n0q-wmst", bbox, "image/png", fr, transparent=True, srs_key="SRS", version="1.1.1")
    return Image.open(io.BytesIO(_get(url, opener=opener))).convert("RGBA"), fr, url


def _not_blank(im, min_std=6.0):
    st = ImageStat.Stat(im.convert("L"))
    return st.stddev[0] >= min_std, round(st.stddev[0], 1), round(st.mean[0], 1)


def fetch_goes(bbox, when_utc, opener=None):
    """GOES-East GeoColor nearest the frame; GIBS lags 10-40 min, so step back until a non-blank image comes back."""
    last = None
    for back in (0, 10, 20, 30, 45, 60, 90):
        t = datetime.fromtimestamp(when_utc.timestamp() - back * 60 - (when_utc.timestamp() % 600), timezone.utc)
        url = wms_url(GIBS, "GOES-East_ABI_GeoColor", bbox, "image/jpeg", t)
        try:
            im = Image.open(io.BytesIO(_get(url, opener=opener))).convert("RGB")
        except Exception as ex:
            last = str(ex); continue
        ok, sd, mean = _not_blank(im)
        if ok and mean > 4: return im, t, url
        last = f"blank (sd {sd})"
    raise RuntimeError("GOES unavailable: " + str(last))


def fetch_blackmarble(bbox, opener=None):
    url = wms_url(GIBS, "VIIRS_Black_Marble", bbox, "image/png", transparent=True)
    return Image.open(io.BytesIO(_get(url, opener=opener))).convert("RGB"), url


# ------------------------------------------------------------------ drawing helpers
def _label(d, xy, txt, size, fill=(255, 255, 255, 235), anchor="la"):
    f = font(size * S)
    d.text((xy[0] + 1.5 * S, xy[1] + 1.5 * S), txt, font=f, fill=(0, 0, 0, 200), anchor=anchor)
    d.text(xy, txt, font=f, fill=fill, anchor=anchor)


def _wordmark(d, x, y):
    f = font(20 * S); sp = 2.6 * S
    for ch in "BLACKOUT.NETWORK":
        d.text((x + 1.2 * S, y + 1.2 * S), ch, font=f, fill=(0, 0, 0, 170), anchor="ls")
        d.text((x, y), ch, font=f, fill=(255, 255, 255, 245), anchor="ls"); x += d.textlength(ch, font=f) + sp


def _grade(img):
    """Top and bottom dark gradient (text-free bands where X crops), applied before any text."""
    vg = Image.new("L", (W * S, H * S), 0); vd = ImageDraw.Draw(vg)
    for i in range(H * S):
        t = i / (H * S); v = 0
        if t < 0.18: v = int(150 * (1 - t / 0.18) ** 2)
        if t > 0.62: v = max(v, int(190 * ((t - 0.62) / 0.38) ** 1.6))
        vd.line([(0, i), (W * S, i)], fill=v)
    return Image.composite(Image.new("RGBA", (W * S, H * S), (4, 6, 12, 255)), img, vg)


def _finish(img):
    out = io.BytesIO()
    img.convert("RGB").resize((W, H), Image.LANCZOS).save(out, "JPEG", quality=92, subsampling=0, optimize=True)   # Pillow writes no EXIF here
    return out.getvalue()


def _marker(d, x, y, r, fill, outline=(255, 255, 255, 255), w=2):
    d.ellipse([x - r * S, y - r * S, x + r * S, y + r * S], fill=fill, outline=outline, width=w * S)


def night_base(goes, bm):
    """Black Marble city lights (gamma-tamed) screened with a softened GOES GeoColor cloud deck: crisp lights, real current clouds."""
    lights = bm.resize((W * S, H * S), Image.LANCZOS).point(lambda v: int(255 * ((v / 255) ** 1.8) * 0.8))
    clouds = ImageEnhance.Brightness(goes.resize((W * S, H * S), Image.LANCZOS).filter(ImageFilter.GaussianBlur(14))).enhance(0.8)
    return ImageChops.screen(lights, clouds)


def day_base(goes):
    return ImageEnhance.Brightness(goes.resize((W * S, H * S), Image.LANCZOS).filter(ImageFilter.GaussianBlur(1.2))).enhance(0.9)


def radar_echo_in_poly(radar, bbox, ring):
    """Share of polygon pixels with a radar echo (alpha > 0) and the share that is 45+ dBZ-ish (red/magenta)."""
    px = [to_px(bbox, lo, la) for lo, la in ring]
    xs = [p[0] for p in px]; ys = [p[1] for p in px]
    tot = hit = core = 0
    rr = radar.resize((W * S, H * S)) if radar.size != (W * S, H * S) else radar
    pix = rr.load()
    step = max(2, int(min(max(xs) - min(xs), max(ys) - min(ys)) / 40) or 2)
    for x in range(int(max(0, min(xs))), int(min(W * S - 1, max(xs))), step):
        for y in range(int(max(0, min(ys))), int(min(H * S - 1, max(ys))), step):
            if not inpoly(x, y, px): continue
            tot += 1; r, g, b, a = pix[x, y]
            if a > 40:
                hit += 1
                if r > 200 and g < 120: core += 1
    return (hit / tot if tot else 0.0), (core / tot if tot else 0.0), tot


# ------------------------------------------------------------------ the two layouts
def compose_alert(ring, event, area_line, frame_label, city=None, big_city=None, when_utc=None, tzname="", opener=None):
    """ring: [(lon, lat), ...] NWS polygon. event: 'TORNADO WARNING'. area_line: 'HARRIS COUNTY, TX'. city/big_city: dicts {name, lat, lon}.
    Returns (jpeg_bytes, meta). Raises when a required layer cannot be fetched (the caller then holds the post)."""
    when_utc = when_utc or datetime.now(timezone.utc)
    bbox, mpp = frame_for(ring)
    radar, fr, r_url = fetch_radar(bbox, when_utc, opener)
    goes, gt, g_url = fetch_goes(bbox, fr, opener)
    cy = sum(p[1] for p in ring) / len(ring); cx = sum(p[0] for p in ring) / len(ring)
    night = sun_elev(cy, cx, fr) < 8      # GeoColor already blends in its night layer in twilight
    srcs = [{"what": CREDIT_RADAR[0], "license": CREDIT_RADAR[1], "url": r_url, "time": fr.strftime("%Y-%m-%dT%H:%M:%SZ")},
            {"what": CREDIT_GOES[0], "license": CREDIT_GOES[1], "url": g_url, "time": gt.strftime("%Y-%m-%dT%H:%M:%SZ")}]
    if night:
        bm, b_url = fetch_blackmarble(bbox, opener)
        base = night_base(goes, bm); srcs.append({"what": CREDIT_BM[0], "license": CREDIT_BM[1], "url": b_url, "time": "static reference"})
    else:
        base = day_base(goes)
    srcs.append({"what": CREDIT_NWS[0], "license": CREDIT_NWS[1], "url": "", "time": ""})
    echo, core, n_pts = radar_echo_in_poly(radar, bbox, ring)
    pp = [to_px(bbox, lo, la) for lo, la in ring]
    # radar: dimmed everywhere, full strength around the warned cell
    rad = radar.resize((W * S, H * S), Image.LANCZOS)
    mask = Image.new("L", (W * S, H * S), 0); md = ImageDraw.Draw(mask)
    pcx = sum(p[0] for p in pp) / len(pp); pcy = sum(p[1] for p in pp) / len(pp)
    md.ellipse([pcx - 260 * S, pcy - 200 * S, pcx + 260 * S, pcy + 200 * S], fill=255); mask = mask.filter(ImageFilter.GaussianBlur(70 * S))
    a = rad.getchannel("A"); rad.putalpha(Image.composite(a.point(lambda v: int(v * 0.95)), a.point(lambda v: int(v * 0.55)), mask))
    img = Image.alpha_composite(base.convert("RGBA"), rad)
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0)); gd = ImageDraw.Draw(glow)
    gd.polygon(pp, fill=(255, 40, 40, 30)); gd.line(pp + [pp[0]], fill=(255, 70, 60, 255), width=7 * S, joint="curve")
    img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(9 * S)))
    fl = Image.new("RGBA", img.size, (0, 0, 0, 0)); ImageDraw.Draw(fl).polygon(pp, fill=(255, 60, 50, 22)); img = Image.alpha_composite(img, fl)
    ImageDraw.Draw(img).line(pp + [pp[0]], fill=(255, 255, 255, 255), width=3 * S, joint="curve")
    img = _grade(img)
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
    labels = []
    if big_city and big_city.get("name"):
        x, y = to_px(bbox, big_city["lon"], big_city["lat"])
        if 80 * S < x < (W - 160) * S and 0.2 * H * S < y < 0.78 * H * S and not inpoly(x, y, pp):
            _marker(d, x, y, 5, (255, 255, 255, 235), (0, 0, 0, 160), 1); _label(d, (x + 16 * S, y - 9 * S), big_city["name"].upper(), 15); labels.append(big_city["name"])
    if city and city.get("name"):
        x, y = to_px(bbox, city["lon"], city["lat"])
        if 0 < x < W * S and 0.15 * H * S < y < 0.8 * H * S:
            _marker(d, x, y, 6, (255, 70, 60, 255)); _label(d, (x - 22 * S, y + 4 * S), city["name"].upper(), 15, anchor="ra"); labels.append(city["name"])
    lx = min(p[0] for p in pp); ty = sum(p[1] for p in pp) / len(pp)
    f = font(20 * S); bw = d.textlength(event, font=f) + 28 * S
    bx = max(40 * S, lx - 70 * S - bw); by = max(0.2 * H * S, ty - 120 * S)
    d.rounded_rectangle([bx, by, bx + bw, by + 40 * S], radius=6 * S, fill=(214, 32, 32, 245))
    d.text((bx + 14 * S, by + 20 * S), event, font=f, fill=(255, 255, 255, 255), anchor="lm")
    tgt = pp[min(range(len(pp)), key=lambda i: pp[i][1])]
    d.line([(bx + bw, by + 20 * S), (tgt[0], tgt[1])], fill=(255, 255, 255, 220), width=2 * S)
    _label(d, (bx + bw, by + 52 * S), area_line.upper(), 14, anchor="ra")
    _wordmark(d, 52 * S, 600 * S)
    _label(d, (1148 * S, 600 * S), ("NEXRAD RADAR + GOES-EAST · " + frame_label).upper(), 13, fill=(255, 255, 255, 200), anchor="rs")
    img = Image.alpha_composite(img, ov)
    jpg = _finish(img)
    ok_goes, sd, mean = _not_blank(goes)
    meta = {"kind": "radar_composite", "night": night, "mpp": round(mpp), "bbox": [round(v, 1) for v in bbox], "radar_time": fr.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "goes_time": gt.strftime("%Y-%m-%dT%H:%M:%SZ"), "radar_age_min": round((when_utc - fr).total_seconds() / 60, 1),
            "goes_age_min": round((fr - gt).total_seconds() / 60, 1), "echo_in_polygon": round(echo, 3), "core_in_polygon": round(core, 3),
            "poly_samples": n_pts, "goes_ok": ok_goes, "goes_sd": sd, "labels": labels, "sources": srcs, "bytes": len(jpg)}
    return jpg, meta


def compose_mapcard(lat, lon, tag, place_line, when_label, opener=None):
    """A located map card: NASA Black Marble around the pin, a red pin, the story's category tag and place. Honest about what it is
    (a map of the place, not a photo of the event), so x7_poster scores it low on 'event' and it goes to the operator as a HOLD."""
    bbox, mpp = frame_for([(lon - 0.4, lat - 0.25), (lon + 0.4, lat + 0.25)], min_mpp=500, max_mpp=2500, frac=0.3, cx_at=0.5, cy_at=0.48)
    bm, b_url = fetch_blackmarble(bbox, opener)
    img = Image.alpha_composite(bm.resize((W * S, H * S), Image.LANCZOS).point(lambda v: int(255 * ((v / 255) ** 1.4) * 0.95)).convert("RGBA"),
                                Image.new("RGBA", (W * S, H * S), (8, 10, 20, 40)))
    img = _grade(img)
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
    x, y = to_px(bbox, lon, lat)
    for r, a in ((34, 40), (22, 80)): d.ellipse([x - r * S, y - r * S, x + r * S, y + r * S], outline=(255, 60, 50, a), width=3 * S)
    _marker(d, x, y, 8, (255, 60, 50, 255))
    f = font(20 * S); bw = d.textlength(tag, font=f) + 28 * S
    bx = max(40 * S, x - bw - 60 * S); by = max(0.2 * H * S, y - 100 * S)
    d.rounded_rectangle([bx, by, bx + bw, by + 40 * S], radius=6 * S, fill=(214, 32, 32, 245))
    d.text((bx + 14 * S, by + 20 * S), tag, font=f, fill=(255, 255, 255, 255), anchor="lm")
    _label(d, (bx + bw, by + 52 * S), place_line.upper(), 14, anchor="ra")
    _wordmark(d, 52 * S, 600 * S)
    _label(d, (1148 * S, 600 * S), ("NASA BLACK MARBLE · " + when_label).upper(), 13, fill=(255, 255, 255, 200), anchor="rs")
    jpg = _finish(Image.alpha_composite(img, ov))
    return jpg, {"kind": "map_card", "mpp": round(mpp), "sources": [{"what": CREDIT_BM[0], "license": CREDIT_BM[1], "url": b_url, "time": "static reference"}], "bytes": len(jpg)}
