import os, unittest
JS = open(os.path.join(os.path.dirname(__file__), "..", "signal_map_static", "globe3.js"), encoding="utf-8").read()
class AuroraCurtains(unittest.TestCase):
    """Matt Dec 5 2026: 3D curtains 100-300 km up with a green-dominant body, a visible soft crimson upper curtain, and blue/violet lower fringes and ends."""
    def test_custom_3d_layer_through_the_globe_projection(self):
        self.assertIn('id: "g3-aur3d", type: "custom", renderingMode: "3d"', JS)
        self.assertIn("projectTileFor3D(a_pos, a_ele)", JS)
        self.assertIn("var AC_LO = 100000, AC_HI = 300000;", JS)
    def test_colours_and_zoom_rays(self):
        # Real aurora ramp, not the earlier all-pink/magenta curtains.
        self.assertIn("green = vec3(", JS)
        self.assertIn("ygreen = vec3(", JS)
        self.assertIn("crimson = vec3(", JS)
        self.assertIn("bluev = vec3(", JS)
        self.assertIn("violet = vec3(", JS)
        self.assertNotIn("pink = vec3(1.0, 0.36, 0.72)", JS)
        self.assertNotIn("Colour by height: pink lower border", JS)
        self.assertIn("u_det, sm(2.5, 5.5, z)", JS)
        # The #620 height profile faded the tops (exp(-2.4)) and a too-thin foot, so crimson and blue did not read. Lock the visible follow-up.
        self.assertNotIn("exp(-2.4 * v_v)", JS)
        self.assertIn("float tip = smoothstep(0.58, 0.72, v_v)", JS)
        self.assertIn("smoothstep(0.62 + topShift, 0.82 + topShift, v_v)", JS)
        self.assertIn("0.62 * foot", JS)
        self.assertIn("0.72 * ends * low", JS)
    def test_follows_the_aurora_toggle_and_fails_soft(self):
        self.assertIn('vis("g3-aur3d", S.aurora)', JS)
        self.assertIn("AC.err = String(e && e.message || e)", JS)
if __name__ == "__main__": unittest.main()
