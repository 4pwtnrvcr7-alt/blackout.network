# UFO / UAP X-card overlay (t297u, aligned to earthquake card 5)

Font: Inter variable (`Inter-VariableFont_opsz,wght.ttf`), opsz 14, weight 500.

Canonical 1024x1024 overlay (`overlay_spec_t297u.py`), measured to match earthquake card 5:

- Red dot: `#6A2024` (the measured earthquake-card color; clearly visible on these cards), 41px, top-left of the box at (85, 126)
- Headline: two lines, `#EBEBEB`, size 63.2 (cap height of H is 46px), ink left edge x=89, cap tops y=211 and y=288 — "UFO / UAP" / "DETECTED"
- Watermark: `#818284`, 24px, ink left edge x=85, baseline y=966 — "blackout.network"

Rotation (10 cards, no E): A B C D F G H I J K.

Card A artwork is shifted 32px right and 48px down so the reticle bracket clears DETECTED; the revealed strip is filled with the existing dark-sky grain.
Card J had a faint inpaint smudge beside the new dot; it was flattened and re-grained before the overlay was applied.
