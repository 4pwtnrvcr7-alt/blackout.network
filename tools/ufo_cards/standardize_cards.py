"""Standardize the UFO/UAP X cards: remove the baked-in dot/title/watermark, draw ONE identical overlay on every card (style of card J).
Usage: python3 std_cards.py   (reads cards/orig_<k>.png, writes cards/std_<k>.png)"""
import cv2, numpy as np, json, sys
from PIL import Image, ImageDraw, ImageFont
FONT = "/usr/share/fonts/truetype/sand-box/google/Inter/Inter-VariableFont_opsz,wght.ttf"
OFFWHITE = (236, 232, 223); GRAY = (141, 142, 144); CRIMSON = (205, 18, 40)
DOT_C, DOT_R = (62, 64), 16
TITLE = dict(x=46, size=31.5, wght=500, track=0.4, caps_top=110, pitch=43)   # caps_top = top of cap height of line 1
WM = dict(x=46, size=23.0, wght=500, track=0.76, baseline=987)
SS = 4

def _font(size, wght):
    f = ImageFont.truetype(FONT, int(round(size * SS)))
    try: f.set_variation_by_axes([14, wght])    # opsz, wght
    except Exception:
        f.set_variation_by_axes([wght])
    return f

def _text(d, x, y_base, s, font, fill, track_px):
    cx = x * SS
    for ch in s:
        d.text((cx, y_base * SS), ch, font=font, fill=fill, anchor="ls")
        cx += font.getlength(ch) + track_px * SS
    return cx / SS

def overlay(size=(1024, 1024)):
    W, H = size
    L = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0)); d = ImageDraw.Draw(L)
    cx, cy = DOT_C; d.ellipse([(cx - DOT_R) * SS, (cy - DOT_R) * SS, (cx + DOT_R) * SS, (cy + DOT_R) * SS], fill=CRIMSON + (255,))
    ft = _font(TITLE["size"], TITLE["wght"]); cap = ft.getbbox("H", anchor="ls")[1] * -1 / SS
    base1 = TITLE["caps_top"] + cap
    _text(d, TITLE["x"], base1, "UFO / UAP", ft, OFFWHITE + (255,), TITLE["track"])
    _text(d, TITLE["x"], base1 + TITLE["pitch"], "DETECTED", ft, OFFWHITE + (255,), TITLE["track"])
    fw = _font(WM["size"], WM["wght"])
    _text(d, WM["x"], WM["baseline"], "blackout.network", fw, GRAY + (255,), WM["track"])
    return L.resize((W, H), Image.LANCZOS)

# per-card zones where the old dot / title / watermark live (x0,y0,x1,y1); found by tools in the audit, kept explicit for reproducibility
ZONES = {
 "a": [(20, 20, 520, 300), (20, 920, 340, 1010)], "b": [(20, 20, 520, 280), (20, 920, 340, 1010)],
 "c": [(20, 20, 520, 330), (20, 920, 340, 1010)], "d": [(20, 20, 520, 300), (20, 920, 340, 1010)],
 "f": [(20, 60, 520, 340), (20, 915, 340, 1000)], "g": [(20, 110, 520, 360), (20, 930, 340, 1000)],
 "h": [(20, 220, 520, 490), (20, 940, 340, 1005)], "i": [(20, 55, 520, 370), (20, 930, 340, 1000)],
 "j": [(20, 20, 520, 220), (20, 940, 340, 1010)], "k": [(20, 20, 520, 220), (20, 940, 340, 1010)],
 "b2": [],
}

def text_mask(img, zones):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV); g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    light = (g > 60) & (hsv[..., 1] < 100)
    red = (hsv[..., 1] > 90) & (g > 40) & ((hsv[..., 0] < 10) | (hsv[..., 0] > 168))
    m = np.zeros(g.shape, np.uint8)
    for x0, y0, x1, y1 in zones:
        z = np.zeros_like(m); z[y0:y1, x0:x1] = 1
        m |= ((light | red) & (z > 0)).astype(np.uint8)
    # soft glyph edges: include everything slightly above the local background around detected glyphs
    return m

def remove(img, zones):
    m = text_mask(img, zones)
    grow = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
    # second pass: pick up anti-aliased fringe (pixels brighter than the local median by a margin) next to the glyphs
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    med = cv2.medianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), 31).astype(np.float32)
    near = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))) > 0
    fringe = near & (g > med + 2.5)
    mask = (cv2.dilate(((grow > 0) | fringe).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))) * 255).astype(np.uint8)
    out = cv2.inpaint(img, mask, 6, cv2.INPAINT_TELEA)
    # restore film grain inside the patch: estimate noise from a ring just outside it
    ring = (cv2.dilate(mask, np.ones((41, 41), np.uint8)) > 0) & (mask == 0)
    hp = img.astype(np.float32) - cv2.GaussianBlur(img.astype(np.float32), (0, 0), 2.0)
    sd = hp[ring].std(axis=0) if ring.sum() > 50 else np.zeros(3)
    rng = np.random.default_rng(7)
    noise = rng.normal(0, 1, img.shape).astype(np.float32) * sd * 1.0
    noise = cv2.GaussianBlur(noise, (0, 0), 0.6)
    soft = cv2.GaussianBlur(mask.astype(np.float32) / 255.0, (0, 0), 2.5)[..., None]
    res = out.astype(np.float32) * 1.0 + noise * (mask[..., None] > 0)
    res = img.astype(np.float32) * (1 - soft) + res * soft
    return np.clip(res, 0, 255).astype(np.uint8), mask

def standardize(k):
    img = cv2.imread(f"cards/orig_{k}.png")
    clean, mask = remove(img, ZONES[k])
    base = Image.fromarray(cv2.cvtColor(clean, cv2.COLOR_BGR2RGB)).convert("RGBA")
    out = Image.alpha_composite(base, overlay(base.size)).convert("RGB")
    out.save(f"cards/std_{k}.png"); Image.fromarray(cv2.cvtColor(clean, cv2.COLOR_BGR2RGB)).save(f"cards/clean_{k}.png")
    cv2.imwrite(f"cards/mask_{k}.png", mask)
    return out

if __name__ == "__main__":
    for k in (sys.argv[1:] or "abcdfghijk"): standardize(k); print("ok", k)
