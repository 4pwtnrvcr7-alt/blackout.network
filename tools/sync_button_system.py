#!/usr/bin/env python3
"""Stamp app/button_system.css into the three shared sheets between its begin/end markers (append when absent).
Run from the repo root: python3 tools/sync_button_system.py [--check]   (--check exits 1 if a sheet is out of date; tests use the same text)"""
import re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1] / "app"
SRC = (ROOT / "button_system.css").read_text(encoding="utf-8").rstrip("\n") + "\n"
SHEETS = ["static/sitenav.css", "theme_static/theme.css", "wire_v2_static/wire2.css"]
PAT = re.compile(r"/\* BN-BUTTON-SYSTEM v3 begin.*?/\* BN-BUTTON-SYSTEM v3 end \*/\n?", re.S)
def stamp(text):
    return PAT.sub(lambda m: SRC, text) if PAT.search(text) else text.rstrip("\n") + "\n" + SRC
def main():
    bad = 0
    for rel in SHEETS:
        p = ROOT / rel; old = p.read_text(encoding="utf-8"); new = stamp(old)
        if new != old:
            bad += 1
            if "--check" not in sys.argv: p.write_text(new, encoding="utf-8"); print("updated", rel)
            else: print("OUT OF DATE", rel)
    sys.exit(1 if (bad and "--check" in sys.argv) else 0)
main()
