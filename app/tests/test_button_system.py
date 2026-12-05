"""One cohesive button system (Matt t567u, Dec 4 2026): tokens, roles, states, casing, and the three defects he circled."""
from __future__ import annotations

import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "button_system.css").read_text(encoding="utf-8").rstrip("\n") + "\n"
SHEETS = {
    "sitenav.css": ROOT / "static" / "sitenav.css",
    "theme_static/theme.css": ROOT / "theme_static" / "theme.css",
    "wire_v2_static/wire2.css": ROOT / "wire_v2_static" / "wire2.css",
}


class ButtonSystem(unittest.TestCase):
    def test_every_shared_sheet_carries_the_canonical_block(self):
        for label, p in SHEETS.items():
            with self.subTest(sheet=label):
                self.assertIn(SRC, p.read_text(encoding="utf-8"), f"{label} is out of date: run python3 tools/sync_button_system.py")
        r = subprocess.run([sys.executable, str(ROOT.parent / "tools" / "sync_button_system.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_tokens_roles_and_states_exist(self):
        for tok in ("--bn-btn-ink", "--bn-btn-fill", "--bn-btn-line", "--bn-btn-pri-fill", "--bn-btn-red", "--bn-btn-gap", "--bn-btn-ico", "--bn-btn-dis", "--bn-chip-h"):
            self.assertIn(tok + ":", SRC)
        for cls in (".bn-btn--pri", ".bn-btn--ghost", ".bn-btn--icon", ".bn-btn--danger", ".bn-btn--sm"):
            self.assertIn(cls, SRC)
        for st in (":active", ":focus-visible", "[disabled]", "(hover:hover) and (pointer:fine)", "(hover:none)"):
            self.assertIn(st, SRC)
        self.assertIn("border-radius:9999px!important", SRC)
        self.assertIn("text-transform:uppercase!important", SRC)

    def test_hover_is_gated_to_real_hover_devices(self):
        # A bare :hover fill sticks after a tap on iPhone; every hover rule in the block sits inside the (hover:hover) media query.
        outside = re.sub(r"/\*.*?\*/", "", SRC, flags=re.S)
        outside = re.sub(r"@media \(hover:hover\) and \(pointer:fine\)\{.*?\n\}\n", "", outside, flags=re.S)
        for line in outside.splitlines():
            if ":hover" in line:
                self.assertIn("(hover:none)", SRC)
                self.assertIn(":not(:active,:focus-visible,[hidden]):hover", line, line)

    def test_story_page_uses_the_system(self):
        css = (ROOT / "story_v4.py").read_text(encoding="utf-8")
        a = css.index(".s4-next{"); b = css.index(".s4-acts{")
        card = css[a:b]
        rule = card.split("}", 1)[0] + "}"                      # only the .s4-next card rule, not the arrow circle
        self.assertNotIn("background:#fff", card)               # the huge solid white pill
        self.assertIn("border:1px solid var(--bn-pill-bd", card)
        # Matt Dec 5 t602u: this is a story card, not a stadium pill. The 9999px radius is what kept reintroducing the oversized button.
        # The small .s4-nexta arrow may stay a 40px circle (9999px).
        self.assertNotIn("border-radius:9999px", rule)
        self.assertIn("border-radius:16px", rule)
        self.assertNotIn("-webkit-line-clamp", card)            # full headline, never truncated
        self.assertIn("text-transform:uppercase", card)         # the NEXT STORY label only
        pill = css[css.index(".s4-pill{"):css.index(".s4-pill-xs{")]
        self.assertNotIn("font:600 13px", pill)
        self.assertNotIn("min-height:46px", pill)

    def test_home_hero_pill_is_not_see_through(self):
        css = (ROOT / "intro_sx_static" / "intro.css").read_text(encoding="utf-8")
        m = re.search(r"\.sx-btn\{([^}]*)\}", css)
        self.assertIn("background:rgba(5,6,10,.66)", m.group(1))
        self.assertNotIn("rgba(0,0,0,.08)", m.group(1))

    def test_icon_only_wire_controls_have_names(self):
        src = (ROOT / "wire_timeline.py").read_text(encoding="utf-8")
        for bid, name in (("tl_when", "Date"), ("tl_cond", "Condense")):
            m = re.search(r'<button[^>]*id="%s"[^>]*>' % bid, src)
            self.assertIn('aria-label="%s"' % name, m.group(0))


if __name__ == "__main__":
    unittest.main()
