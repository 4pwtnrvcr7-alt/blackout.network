"""t297u canonical overlay (parent's spec, 1024x1024): crimson dot d=42 at (84,126) top-left of dot bbox, 2-line headline x=84 cap-top y=204 size 64 pitch 74,
watermark x=84 baseline y=946 size 28. Draws on cards/clean_<k>.png (old overlay already inpainted away)."""
import sys, io, base64
from PIL import Image, ImageDraw, ImageFont
FONT = "/usr/share/fonts/truetype/sand-box/google/Inter/Inter-VariableFont_opsz,wght.ttf"
SS = 4
DOT = (0xA8, 0x1E, 0x24); TXT = (0xE8, 0xE6, 0xE1); GRAY = (0x8A, 0x8A, 0x8A)
def font(sz, w):
    f = ImageFont.truetype(FONT, int(sz * SS)); f.set_variation_by_axes([14, w]); return f
def text(d, x, yb, s, f, fill, track):
    cx = x * SS
    for ch in s:
        d.text((cx, yb * SS), ch, font=f, fill=fill, anchor="ls"); cx += f.getlength(ch) + track * SS
def overlay():
    L = Image.new("RGBA", (1024 * SS, 1024 * SS), (0, 0, 0, 0)); d = ImageDraw.Draw(L)
    d.ellipse([84 * SS, 126 * SS, (84 + 42) * SS, (126 + 42) * SS], fill=DOT + (255,))
    ft = font(64, 500); cap = -ft.getbbox("H", anchor="ls")[1] / SS
    b1 = 204 + cap
    text(d, 84, b1, "UFO / UAP", ft, TXT + (255,), 0.6); text(d, 84, b1 + 74, "DETECTED", ft, TXT + (255,), 0.6)
    text(d, 84, 946, "blackout.network", font(28, 500), GRAY + (255,), 0.5)
    return L.resize((1024, 1024), Image.LANCZOS)
if __name__ == "__main__":
    ov = overlay(); print("font:", FONT, "wght 500 opsz 14")
    for k in "abcdfghijk":
        im = Image.open(f"cards/clean_{k}.png").convert("RGBA"); im.alpha_composite(ov); im.convert("RGB").save(f"cards/spec_{k}.png")
    print(ov.getbbox())
