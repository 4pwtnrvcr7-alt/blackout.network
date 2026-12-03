#!/usr/bin/env python3
"""Dec 2 2026: earthquake divider photos for the newsletter 'Weather & Disasters' section (a hurricane photo sat over a quake story).
Public-domain Wikimedia Commons photos of real earthquake damage, graded like the other dividers (1200x600, bottom fades to black).
Adds entries to app/newsletter_pool.json (topic "hazards", kind "quake") and app/theme_static/media/<name>.b64. Run on the box."""
import base64, io, json, os, re, subprocess, sys, time
import requests
from PIL import Image, ImageEnhance

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEDIA = os.path.join(ROOT, "app", "theme_static", "media"); POOL = os.path.join(ROOT, "app", "newsletter_pool.json")
H = {"User-Agent": "blackout.network-newsletter-research/1.0 (contact via blackout.network)"}
W, HT = 1200, 600
SRC = [  # name, exact Commons file title, crop focus y, sat, brightness
    ("nlhazqa-d.jpg", "File:2011 Oklahoma earthquake damage.jpg", 0.55, 0.8, 1.0),
    ("nlhazqb-d.jpg", "File:USGS - 1971 San Fernando earthquake - Collapse of Newhall Pass interchange.jpg", 0.45, 0.8, 1.05),
    ("nlhazqc-d.jpg", "File:2023 Turkey Earthquake Damage 2.jpg", 0.5, 0.8, 1.0),
    ("nlhazqd-d.jpg", "File:1933 Long Beach earthquake damage 1.jpg", 0.5, 0.0, 1.1),
]
def strip(s): return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s or "")).strip()
def info(title):
    r = requests.get("https://commons.wikimedia.org/w/api.php", headers=H, timeout=40, params=dict(
        action="query", titles=title, prop="imageinfo", iiprop="url|size|extmetadata", iiurlwidth=1600, format="json")).json()
    return list(r["query"]["pages"].values())[0]
def get(url):
    for i in range(5):
        r = subprocess.run(["curl", "-sL", "-m", "90", "-A", H["User-Agent"], "-w", "%{http_code}", "-o", "/tmp/_nlq.bin", url], capture_output=True, text=True)
        if r.stdout.strip() == "200":
            b = open("/tmp/_nlq.bin", "rb").read()
            if b[:3] == b"\xff\xd8\xff" or b[:3] == b"\x89PN": return b
        time.sleep(8 + 8 * i)
    raise SystemExit("download failed " + url)
def grade(im, focus, sat, bri):
    im = im.convert("RGB"); w, h = im.size; th = int(w * HT / W)
    if th > h: nw = int(h * W / HT); x = (w - nw) // 2; im = im.crop((x, 0, x + nw, h))
    else: y = int((h - th) * focus); im = im.crop((0, y, w, y + th))
    im = ImageEnhance.Brightness(ImageEnhance.Color(im.resize((W, HT), Image.LANCZOS)).enhance(sat)).enhance(bri); px = im.load()
    for y in range(HT):
        t = max(0.0, (y - HT * 0.58) / (HT * 0.42)); k = 1 - min(1.0, t) ** 1.25
        if y > HT - 6: k = 0.0
        for x in range(W):
            r, g, b = px[x, y]; px[x, y] = (int(r * k), int(g * k), int(b * k))
    return im
def main():
    d = json.load(open(POOL)); have = {i["name"] for i in d["images"]}
    for im_ in d["images"]:
        if im_["topic"] == "hazards" and "kind" not in im_:
            im_["kind"] = "fire" if re.search(r"fire", im_["title"], re.I) else "storm"
    for name, title, focus, sat, bri in SRC:
        p = info(title); ii = p["imageinfo"][0]; m = ii["extmetadata"]
        lic = strip(m.get("LicenseShortName", {}).get("value"))
        if not re.search(r"public domain|cc0|cc by", lic, re.I): raise SystemExit(f"licence not allowed: {title} {lic}")
        out = os.path.join(MEDIA, name + ".b64")
        if not os.path.exists(out):
            g = grade(Image.open(io.BytesIO(get(ii["thumburl"].split("?")[0]))), focus, sat, bri); time.sleep(5)
            for q in (80, 74, 68):
                b = io.BytesIO(); g.save(b, "JPEG", quality=q, optimize=True, progressive=True, subsampling=0 if q > 74 else 2)
                if b.tell() < 95_000: break
            open(out, "w").write(base64.b64encode(b.getvalue()).decode())
        size = len(base64.b64decode(open(out).read()))
        ent = {"name": name, "topic": "hazards", "kind": "quake", "title": re.sub(r"^File:", "", p["title"]).rsplit(".", 1)[0],
               "page": ii["descriptionurl"], "license": lic, "artist": strip(m.get("Artist", {}).get("value"))[:160] or "USGS", "bytes": size}
        d["images"] = [i for i in d["images"] if i["name"] != name] + [ent]; print(name, lic, size // 1024, "KB", flush=True)
    json.dump(d, open(POOL, "w"), indent=1)
if __name__ == "__main__": main()
