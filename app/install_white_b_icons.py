"""Materialize raster icons from the committed base64 master (text-safe in git).
Run at Docker build (see Dockerfile). Pillow is already in requirements.txt.
Matt, Dec 1 2026 (t134u/t135u/t136u): lowercase Montserrat 700 'b' (same glyph as the
home-page wordmark), small, optically centered on the bottom-right rule-of-thirds
intersection of a pitch-black 1:1 square, with generous padding.
"""
from __future__ import annotations

import base64
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageFilter

BASE = Path(__file__).resolve().parent
B64 = BASE / "static" / "brand" / "white_b_master.b64"
SHARE_B64 = BASE / "static" / "brand" / "share-logo-1200.b64"
IMG = BASE / "static" / "img"
PWA = BASE / "static" / "pwa"
SOC = BASE / "static" / "social"


def _master() -> Image.Image:
    raw = base64.b64decode("".join(B64.read_text().split()))
    im = Image.open(BytesIO(raw)).convert("RGB")
    if im.size != (512, 512):
        im = im.resize((512, 512), Image.Resampling.LANCZOS)
    return im


def _resize(master: Image.Image, size: int, sharpen: bool = False) -> Image.Image:
    out = master.resize((size, size), Image.Resampling.LANCZOS)
    if sharpen and size <= 48:
        out = out.filter(ImageFilter.UnsharpMask(radius=0.6, percent=80, threshold=2))
    return out.convert("RGB")


def _maskable(master: Image.Image, size: int = 512, frac: float = 1.0) -> Image.Image:
    # The mark is already composed with rule-of-thirds padding; do not shrink or
    # re-center it (that would pull the corner 'b' toward the middle).
    if master.size == (size, size):
        return master.convert("RGB")
    return master.resize((size, size), Image.Resampling.LANCZOS)



def _write_ico(path: Path, images: list[Image.Image]) -> None:
    """Write a multi-size ICO (PNG-compressed frames) so 16/32/48 all ship."""
    from io import BytesIO
    from struct import pack
    frames = [im.convert("RGBA") for im in images]
    entries, blobs = [], []
    offset = 6 + 16 * len(frames)
    for im in frames:
        buf = BytesIO()
        im.save(buf, "PNG", optimize=True)
        blob = buf.getvalue()
        w, h = im.size
        entries.append((w % 256, h % 256, 0, 0, 1, 32, len(blob), offset))
        blobs.append(blob)
        offset += len(blob)
    out = BytesIO()
    out.write(pack("<HHH", 0, 1, len(frames)))
    for e in entries:
        out.write(pack("<BBBBHHII", *e))
    for blob in blobs:
        out.write(blob)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(out.getvalue())


def _save(im: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    im.convert("RGB").save(path, "PNG", optimize=True)


# Refresh-button fill stops from PR #293. Used only on story share logos
# (Matt, Nov 27 8:47 PM ET): background behind the B, dark ink for WCAG AA.
SHARE_YELLOW = (255, 229, 102)  # #FFE566
SHARE_ORANGE = (255, 154, 26)   # #FF9A1A
SHARE_RED = (255, 90, 60)       # #FF5A3C
SHARE_INK = (11, 13, 16)        # #0B0D10
# Luma snap: letter body (>=200) is solid ink, field (<=16) is solid fill,
# anti-aliased edge pixels stay in between so the B shape is unchanged.
_SHARE_MASK_FLOOR = 16
_SHARE_MASK_CEIL = 200
SHARE_SEVERITY = {
    "yellow": SHARE_YELLOW,
    "orange": SHARE_ORANGE,
    "red": SHARE_RED,
}


def share_letter_mask(share: Image.Image) -> Image.Image:
    """Luminance mask of the lowercase b from the committed 1200x1200 white-on-black master."""
    gray = share.convert("L")

    def _x(v: int) -> int:
        if v <= _SHARE_MASK_FLOOR:
            return 0
        if v >= _SHARE_MASK_CEIL:
            return 255
        return int(round((v - _SHARE_MASK_FLOOR) * 255 / (_SHARE_MASK_CEIL - _SHARE_MASK_FLOOR)))

    return gray.point(_x)


def recolor_share_logo(share: Image.Image, bg: tuple[int, int, int], ink: tuple[int, int, int] = SHARE_INK) -> Image.Image:
    """Same lowercase-b shape and framing as share-logo-1200.png, on a solid background."""
    canvas = Image.new("RGB", share.size, bg)
    letter = Image.new("RGB", share.size, ink)
    return Image.composite(letter, canvas, share_letter_mask(share))


def write_severity_share_logos(share: Image.Image | None = None) -> dict[str, Path]:
    """Write /img/share-logo-1200-{yellow,orange,red}.png next to the black master."""
    if share is None:
        if not SHARE_B64.is_file():
            raise FileNotFoundError(SHARE_B64)
        raw = base64.b64decode("".join(SHARE_B64.read_text().split()))
        share = Image.open(BytesIO(raw)).convert("RGB")
        if share.size != (1200, 1200):
            share = share.resize((1200, 1200), Image.Resampling.LANCZOS)
    written = {}
    for name, bg in SHARE_SEVERITY.items():
        dest = IMG / f"share-logo-1200-{name}.png"
        _save(recolor_share_logo(share, bg), dest)
        written[name] = dest
    return written


def install() -> None:
    if not B64.is_file():
        raise SystemExit(f"missing {B64}")
    master = _master()
    _save(master, IMG / "white-b.png")
    _save(_resize(master, 32, True), IMG / "favicon-32.png")
    _write_ico(IMG / "favicon.ico", [
        _resize(master, 16, True),
        _resize(master, 32, True),
        _resize(master, 48, True),
    ])
    rasters = {
        PWA / "icon-16.png": (16, True),
        PWA / "icon-32.png": (32, True),
        PWA / "icon-48.png": (48, True),
        PWA / "icon-96.png": (96, False),
        PWA / "icon-96-v2.png": (96, False),
        PWA / "icon-96-bn3.png": (96, False),
        PWA / "icon-mstile-150.png": (150, False),
        PWA / "apple-touch-icon.png": (180, False),
        PWA / "icon-192.png": (192, False),
        PWA / "icon-192-v2.png": (192, False),
        PWA / "icon-192-bn3.png": (192, False),
        PWA / "icon-512.png": (512, False),
    }
    for path, (size, sharp) in rasters.items():
        _save(_resize(master, size, sharp), path)
    _save(_maskable(master), PWA / "icon-maskable-512.png")
    _save(_resize(master, 168, False), SOC / "white_b_168.png")
    # Widescreen OG cards and notification tiles (same 1:1 mark, generated at image build).
    wide = Image.new("RGB", (1200, 630), (0, 0, 0))
    wide.paste(_resize(master, 630, False), ((1200 - 630) // 2, 0))
    for dest in (
        PWA / "icon-og-1200x630.png",
        PWA / "icon-og-v2-1200x630.png",
        PWA / "icon-og-newsletter-v2.png",
        PWA / "icon-og-newsletter-bn3.png",
    ):
        _save(wide, dest)
    alerts = BASE / "static" / "alerts"
    if alerts.is_dir():
        _save(_resize(master, 192, False), alerts / "icon.png")
        _save(_resize(master, 96, False), alerts / "badge.png")
    tile = _resize(master, 168, False)
    for name in (
        "brand_tile_dark_168.png", "brand_tile_light_168.png",
        "brand_tile_v2_dark_168.png", "brand_tile_v2_light_168.png",
    ):
        _save(tile, SOC / name)
    if SHARE_B64.is_file():
        raw = base64.b64decode("".join(SHARE_B64.read_text().split()))
        share = Image.open(BytesIO(raw)).convert("RGB")
        if share.size != (1200, 1200):
            share = share.resize((1200, 1200), Image.Resampling.LANCZOS)
        _save(share, IMG / "share-logo-1200.png")
        write_severity_share_logos(share)
    print(f"install_white_b_icons: wrote mark and icons under {IMG} and {PWA}", flush=True)


if __name__ == "__main__":
    install()
