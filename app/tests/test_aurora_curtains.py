import os, unittest
JS = open(os.path.join(os.path.dirname(__file__), "..", "signal_map_static", "globe3.js"), encoding="utf-8").read()
class AuroraCurtains(unittest.TestCase):
    """Matt Dec 4 2026 2:43 PM: 3D curtains 100-300 km up, blue/violet/pink, ray detail on zoom."""
    def test_custom_3d_layer_through_the_globe_projection(self):
        self.assertIn('id: "g3-aur3d", type: "custom", renderingMode: "3d"', JS)
        self.assertIn("projectTileFor3D(a_pos, a_ele)", JS)
        self.assertIn("var AC_LO = 100000, AC_HI = 300000;", JS)
    def test_colours_and_zoom_rays(self):
        for c in ("pink", "violet", "blue"): self.assertIn(c + " = vec3(", JS)
        self.assertIn("u_det, sm(2.5, 5.5, z)", JS)
    def test_follows_the_aurora_toggle_and_fails_soft(self):
        self.assertIn('vis("g3-aur3d", S.aurora)', JS)
        self.assertIn("AC.err = String(e && e.message || e)", JS)
if __name__ == "__main__": unittest.main()
