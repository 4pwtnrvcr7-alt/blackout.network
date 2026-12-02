"""t297u / t301u canonical overlay, aligned to earthquake card 5 measurements on the 1024 canvas.

Font: Inter variable, opsz 14, weight 500
  /usr/share/fonts/truetype/sand-box/google/Inter/Inter-VariableFont_opsz,wght.ttf
Headline size 63.2 so the cap height of H is exactly 46 px.
Pen positions are compensated for Inter's left sidebearings so the *ink* left edge
lands at the measured x (headline 89, watermark 85).
Dot color is the measured earthquake-card value #6A2024 (clearly visible on these cards).
"""
from PIL import Image, ImageDraw, ImageFont

FONT = "/usr/share/fonts/truetype/sand-box/google/Inter/Inter-VariableFont_opsz,wght.ttf"
SS = 4
DOT = (0x6A, 0x20, 0x24)      # measured from earthquake card 5
TXT = (0xEB, 0xEB, 0xEB)
GRAY = (0x81, 0x82, 0x84)
HEAD_SIZE = 63.2              # cap height of H == 46.0
WM_SIZE = 24.0
DOT_XY, DOT_D = (85, 126), 41
HEAD_INK_X, CAP1, CAP2 = 89, 211, 288
WM_INK_X, WM_BASE = 85, 966
# Inter wght-500 raster sidebearings (ink left minus pen), measured at SS=4
HEAD_BEARING = 5.0
WM_BEARING = 1.75

def _font(sz, w=500):
    f = ImageFont.truetype(FONT, int(round(sz * SS)))
    f.set_variation_by_axes([14, w])
    return f

def _text(d, x, yb, s, f, fill):
    cx = x * SS
    for ch in s:
        d.text((cx, yb * SS), ch, font=f, fill=fill, anchor="ls")
        cx += f.getlength(ch)

def overlay():
    L = Image.new("RGBA", (1024 * SS, 1024 * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(L)
    x0, y0 = DOT_XY
    # PIL ellipse box is inclusive, so a 41 px diameter ends at x0+40
    d.ellipse([x0 * SS, y0 * SS, (x0 + DOT_D - 1) * SS, (y0 + DOT_D - 1) * SS], fill=DOT + (255,))
    ft = _font(HEAD_SIZE)
    cap = -ft.getbbox("H", anchor="ls")[1] / SS
    b1 = CAP1 + cap
    b2 = CAP2 + cap
    _text(d, HEAD_INK_X - HEAD_BEARING, b1, "UFO / UAP", ft, TXT + (255,))
    _text(d, HEAD_INK_X - HEAD_BEARING, b2, "DETECTED", ft, TXT + (255,))
    _text(d, WM_INK_X - WM_BEARING, WM_BASE, "blackout.network", _font(WM_SIZE), GRAY + (255,))
    return L.resize((1024, 1024), Image.LANCZOS)

if __name__ == "__main__":
    ov = overlay()
    ov.save("overlay_final.png")
    print("font", FONT, "head", HEAD_SIZE, "cap", 46.0, "dot", "#%02X%02X%02X" % DOT)
