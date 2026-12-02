#!/usr/bin/env python3
"""Build the 5 square (1024x1024) earthquake X cards with ONE identical overlay.

The overlay (red dot, 2-line EARTHQUAKE / DETECTED headline, lowercase blackout.network watermark) is lifted pixel-for-pixel from
Matt's reference Card 5 (alpha mattes extracted against an inpainted clean plate), so the typeface, size, colours and placement are
EXACTLY Card 5's. Cards 1-4 get their baked-in text removed (inpaint + grain), are cropped square, and receive that same overlay.

Usage: python3 build_eq_cards.py CARD1 CARD2 CARD3 CARD4 CARD5 OUTDIR     (originals as .jpg paths, in that order)
Zones/crops live in CONFIG so a bad crop or a missed text row is a one-line fix."""
import sys, json, os
import cv2, numpy as np

# native-pixel boxes (x0, y0, x1, y1) that contain baked-in text; (x0, y0, size) square crop window for portrait originals
CONFIG = {
    1: {"zones": [(470, 1750, 1040, 1925)], "crop": (0, 0, 1500)},                              # cup: text centred at the bottom
    2: {"zones": [(380, 185, 1130, 400), (540, 1385, 960, 1440)], "crop": (0, 0, 1500)},          # topo rings
    3: {"zones": [(340, 300, 1160, 545), (500, 1865, 1000, 1925)], "crop": (0, 500, 1500)},       # terrain + red fault line low
    4: {"zones": [(280, 1436, 1220, 1472)], "crop": (0, 0, 1500)},                                  # Chladni: frame typography; composed specially
    5: {"zones": [(110, 290, 790, 510), (110, 170, 200, 260), (110, 1375, 480, 1432)], "crop": (0, 0, 1500)},
}
TITLE_RGB, WM_RGB, DOT_RGB = (235, 235, 235), (129, 130, 132), (107, 32, 36)    # measured peak colours of Card 5
TEMPLATE_ZONES = {"title": (110, 290, 790, 510), "dot": (110, 170, 200, 260), "wm": (110, 1375, 480, 1432)}
OUT = 1024

def text_mask(img, zones, off=25):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY); hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    med = cv2.medianBlur(g, 41)
    cand = ((g.astype(int) - med.astype(int) > off) & (hsv[..., 1] < 120)) | (((hsv[..., 0] < 10) | (hsv[..., 0] > 168)) & (hsv[..., 1] > 90) & (g > 40))
    m = np.zeros(g.shape, np.uint8)
    for x0, y0, x1, y1 in zones:
        z = np.zeros_like(m); z[y0:y1, x0:x1] = 1; m |= (cand & (z > 0)).astype(np.uint8)
    return m

def remove(img, zones):
    """Inpaint the glyphs (CD-36 method): mask + fringe, TELEA inpaint, film grain restored from a ring around the patch."""
    m = text_mask(img, zones)
    if not m.any(): return img.copy(), np.zeros(m.shape, np.uint8)
    grow = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32); med = cv2.medianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), 31).astype(np.float32)
    near = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))) > 0
    fringe = near & (g > med + 2.5)
    mask = (cv2.dilate(((grow > 0) | fringe).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))) * 255).astype(np.uint8)
    out = cv2.inpaint(img, mask, 6, cv2.INPAINT_TELEA)
    ring = (cv2.dilate(mask, np.ones((41, 41), np.uint8)) > 0) & (mask == 0)
    hp = img.astype(np.float32) - cv2.GaussianBlur(img.astype(np.float32), (0, 0), 2.0)
    sd = hp[ring].std(axis=0) if ring.sum() > 50 else np.zeros(3)
    noise = cv2.GaussianBlur(np.random.default_rng(7).normal(0, 1, img.shape).astype(np.float32) * sd, (0, 0), 0.6)
    soft = cv2.GaussianBlur(mask.astype(np.float32) / 255.0, (0, 0), 2.5)[..., None]
    res = out.astype(np.float32) + noise * (mask[..., None] > 0)
    return np.clip(img.astype(np.float32) * (1 - soft) + res * soft, 0, 255).astype(np.uint8), mask

def extract_template(card5):
    """Alpha mattes of Card 5's own overlay, at native size: alpha = (card - clean plate) / (ink - clean plate)."""
    clean, _ = remove(card5, [TEMPLATE_ZONES[k] for k in TEMPLATE_ZONES])
    h, w = card5.shape[:2]; A = {}
    g5 = cv2.cvtColor(card5, cv2.COLOR_BGR2GRAY).astype(np.float32); gc = cv2.cvtColor(clean, cv2.COLOR_BGR2GRAY).astype(np.float32)
    for name, ink in (("title", TITLE_RGB), ("wm", WM_RGB)):
        x0, y0, x1, y1 = TEMPLATE_ZONES[name]; gi = 0.299 * ink[0] + 0.587 * ink[1] + 0.114 * ink[2]
        a = np.clip((g5 - gc) / np.maximum(gi - gc, 20.0), 0, 1)
        z = np.zeros((h, w), np.float32); z[y0:y1, x0:x1] = a[y0:y1, x0:x1]; z[z < 0.04] = 0; A[name] = z
    x0, y0, x1, y1 = TEMPLATE_ZONES["dot"]
    a = np.clip((card5[..., 2].astype(np.float32) - clean[..., 2]) / np.maximum(DOT_RGB[0] - clean[..., 2].astype(np.float32), 20.0), 0, 1)
    z = np.zeros((h, w), np.float32); z[y0:y1, x0:x1] = a[y0:y1, x0:x1]; z[z < 0.04] = 0; A["dot"] = z
    return A, clean

def resize_alpha(a): return cv2.resize(a, (OUT, OUT), interpolation=cv2.INTER_AREA)

def apply_overlay(bg, T):
    out = bg.astype(np.float32)
    for name, rgb in (("title", TITLE_RGB), ("wm", WM_RGB), ("dot", DOT_RGB)):
        a = T[name][..., None]; out = out * (1 - a) + np.array(rgb[::-1], np.float32) * a
    return np.clip(out, 0, 255).astype(np.uint8)

def vignette(bg, T, report):
    """Quiet radial darkening ONLY where the bright backdrop would fight the white text (title block top-left, watermark bottom-left)."""
    g = cv2.cvtColor(bg, cv2.COLOR_BGR2GRAY).astype(np.float32); out = bg.astype(np.float32); H, W = g.shape
    for name, target in (("title", 70.0), ("wm", 60.0)):
        ys, xs = np.nonzero(T[name] > 0.3)
        if not len(xs): continue
        cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2; rx, ry = (xs.max() - xs.min()) * 1.1 + 200, (ys.max() - ys.min()) * 1.3 + 200
        foot = cv2.dilate((T[name] > 0.05).astype(np.uint8), np.ones((21, 21), np.uint8)) > 0
        yy, xx = np.mgrid[0:H, 0:W]; fall = np.clip(1 - (((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2), 0, 1) ** 0.9
        p90 = float(np.percentile(g[foot], 90)); k = 0.0
        while p90 > target and k < 0.6:
            k += 0.05; f = 1 - k * fall; p90 = float(np.percentile((g * f)[foot], 90))
        if k: out = out * (1 - k * fall)[..., None]
        report[f"vignette_{name}"] = round(k, 2); report[f"bg_p90_{name}"] = round(p90, 1)
    return np.clip(out, 0, 255).astype(np.uint8)

OBSidian = (11, 10, 10)   # BGR of #0A0A0B
# Card 4 bottom-frame typography, native 1500 px (measured from the original JPEG)
CARD4_FRAME_TEXT = (280, 1436, 1220, 1472)


def erase_frame_text(img, box=CARD4_FRAME_TEXT):
    """Paint out the whole typographic band on the Chladni frame (not just the glyphs) with sampled frame colour + grain, so no ghost letters remain."""
    x0, y0, x1, y1 = box
    # sample the frame face immediately above and below the lettering, same x-span
    pad = 10
    above = img[max(0, y0 - pad - 8):y0 - 2, x0:x1]
    below = img[y1 + 2:min(img.shape[0], y1 + pad + 8), x0:x1]
    sample = np.concatenate([above.reshape(-1, 3), below.reshape(-1, 3)], axis=0)
    colour = sample.mean(axis=0)
    hp_src = np.concatenate([above, below], axis=0).astype(np.float32)
    grain = hp_src - cv2.GaussianBlur(hp_src, (0, 0), 1.2)
    # tile grain to the band size
    gh, gw = y1 - y0, x1 - x0
    tiled = np.resize(grain, (gh, gw, 3))
    fill = np.clip(colour + tiled, 0, 255)
    out = img.copy().astype(np.float32)
    # soft 2-px edge so the fill doesn't leave a rectangle
    mask = np.zeros(img.shape[:2], np.float32)
    mask[y0:y1, x0:x1] = 1
    soft = cv2.GaussianBlur(mask, (0, 0), 1.1)[..., None]
    out = out * (1 - soft) + np.pad(fill, ((y0, img.shape[0]-y1), (x0, img.shape[1]-x1), (0, 0))) * 0
    # safer composite
    band = out[y0:y1, x0:x1] * 0 + fill
    # actually apply via the soft mask
    full_fill = np.zeros_like(out)
    full_fill[y0:y1, x0:x1] = fill
    out = img.astype(np.float32) * (1 - soft) + full_fill * soft
    hard = (mask > 0.5).astype(np.uint8) * 255
    return np.clip(out, 0, 255).astype(np.uint8), hard


def obsidian_bg(size=OUT, seed=11):
    bg = np.full((size, size, 3), OBSidian, np.float32)
    grain = np.random.default_rng(seed).normal(0, 2.0, (size, size)).astype(np.float32)
    grain = cv2.GaussianBlur(grain, (0, 0), 0.45)[..., None]
    return np.clip(bg + grain, 0, 255).astype(np.uint8)


# Inner sand plate on the 1500 px original, inside the picture-frame bevel and
# well above the original "EARTHQUAKE DETECTED / blackout.network" typography band (y≈1436–1472).
CARD4_INNER = (140, 140, 1340, 1340)


def _luma_burn(bg, alpha, k, dilate, sigma, gamma=1.0):
    """Softly pull down bright sand grains behind type. A wide Gaussian so the falloff is a vignette, not a box."""
    foot = (alpha > 0.08).astype(np.uint8)
    ksz = dilate if dilate % 2 else dilate + 1
    foot = cv2.dilate(foot, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ksz, ksz)))
    soft = cv2.GaussianBlur(foot.astype(np.float32), (0, 0), sigma)
    if soft.max() > 0:
        soft = soft / soft.max()
    luma = cv2.cvtColor(np.clip(bg, 0, 255).astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    return bg * (1 - (k * soft * (luma ** gamma))[..., None])


def compose_chladni(img, T, report):
    """Full-bleed 1024 crop of the inner Chladni sand plate, with a smooth corner vignette plus a
    soft luminance burn behind the red dot, headline, and watermark so Card 5 typography stays
    high-contrast. No shrink-to-corner frame, no leftover original typography."""
    x0, y0, x1, y1 = CARD4_INNER
    bg = cv2.resize(img[y0:y1, x0:x1], (OUT, OUT), interpolation=cv2.INTER_AREA)
    report["crop"] = [x0, y0, x1, y1]
    # Drop any stray template alpha outside the title block so nothing smudges to the right of DETECTED.
    T = {k: v.copy() for k, v in T.items()}
    gate = np.zeros_like(T["title"]); gate[200:345, 80:522] = 1
    T["title"] = T["title"] * gate
    H, W = bg.shape[:2]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    p = 1.15
    fall_tl = cv2.GaussianBlur(np.clip(1 - ((xx / 860) ** p + (yy / 680) ** p), 0, 1), (0, 0), 18)
    fall_bl = cv2.GaussianBlur(np.clip(1 - ((xx / 700) ** p + ((H - 1 - yy) / 350) ** p), 0, 1), (0, 0), 14)
    out = bg.astype(np.float32)
    out = out * (1 - 0.72 * fall_tl[..., None])
    out = out * (1 - 0.68 * fall_bl[..., None])
    out = _luma_burn(out, np.maximum(T["title"], T["dot"]), k=0.88, dilate=110, sigma=42)
    out = _luma_burn(out, T["wm"], k=0.84, dilate=56, sigma=30)
    bg = np.clip(out, 0, 255).astype(np.uint8)
    report["vignette"] = "corner+luma-burn"
    return apply_overlay(bg, T), bg


def shift_down_extend_top(img, shift=90):
    """Slide the frame down `shift` px and fill the new top with a 2D patch of the original top edge
    (low-frequency = the beam at y=0, high-frequency = real stone grain), so the surface and light continue naturally."""
    h, w = img.shape[:2]
    out = np.zeros((h, w, 3), np.float32)
    out[shift:] = img[:h - shift]
    src_h = min(shift, h)
    src = img[:src_h].astype(np.float32)
    lf = cv2.GaussianBlur(src, (0, 0), 16)
    hf = src - lf
    lf0 = lf[0]
    # 2D grain: the real top `src_h` rows, used as a vertical tile with a slight horizontal offset per tile (not per row)
    acc = np.zeros((shift, w, 3), np.float32)
    wgt = np.zeros((shift, w, 1), np.float32)
    step = max(src_h // 2, 16)
    k, y = 0, 0
    win = np.hanning(src_h).astype(np.float32).reshape(-1, 1, 1)
    while y < shift:
        piece = np.roll(hf, k * 41, axis=1)
        y2 = min(y + src_h, shift); ph = y2 - y
        acc[y:y2] += piece[:ph] * win[:ph]
        wgt[y:y2] += win[:ph]
        y += step; k += 1
    tex = acc / np.maximum(wgt, 1e-6)
    out[:shift] = np.clip(lf0 + tex, 0, 255)
    # 28-px cosine blend ending on the real first row
    B = 28
    for j in range(B):
        a = 0.5 - 0.5 * np.cos(np.pi * ((j + 1) / B))
        yi = shift - B + j
        target = lf0 + hf[min(j, src_h - 1)] * (1 - a) + (img[0].astype(np.float32) - lf0) * a
        out[yi] = (1 - a) * out[yi] + a * np.clip(target, 0, 255)
    out[shift] = img[0]
    return np.clip(out, 0, 255).astype(np.uint8)


def build(paths, outdir):
    os.makedirs(outdir, exist_ok=True)
    orig = {k: cv2.imread(p) for k, p in zip(range(1, 6), paths)}
    A, _ = extract_template(orig[5]); T = {k: resize_alpha(v) for k, v in A.items()}
    rep = {}
    bg = None
    for k in range(1, 6):
        cfg = CONFIG[k]; im = orig[k]; r = {"orig_size": im.shape[1::-1], "crop": cfg["crop"]}
        if k == 5:
            bg = cv2.resize(im, (OUT, OUT), interpolation=cv2.INTER_AREA); final = bg     # the reference itself: pixels untouched, only resized
        elif k == 4:
            final, bg = compose_chladni(im, T, r)
        else:
            clean, mask = remove(im, cfg["zones"]); r["inpainted_px"] = int((mask > 0).sum())
            x0, y0, s = cfg["crop"]; sq = clean[y0:y0 + s, x0:x0 + s]
            bg = cv2.resize(sq, (OUT, OUT), interpolation=cv2.INTER_AREA)
            if k == 1:
                bg = shift_down_extend_top(bg, 90); r["shift_down_px"] = 90
            else:
                bg = vignette(bg, T, r)
            final = apply_overlay(bg, T)
        cv2.imwrite(os.path.join(outdir, f"eq_card_{k}.jpg"), final, [cv2.IMWRITE_JPEG_QUALITY, 85, cv2.IMWRITE_JPEG_OPTIMIZE, 1])
        cv2.imwrite(os.path.join(outdir, f"bg_{k}.png"), bg)
        r["bytes"] = os.path.getsize(os.path.join(outdir, f"eq_card_{k}.jpg")); rep[k] = r
    json.dump(rep, open(os.path.join(outdir, "report.json"), "w"), indent=1, default=str)
    return rep

if __name__ == "__main__":
    print(json.dumps(build(sys.argv[1:6], sys.argv[6]), default=str, indent=1))
